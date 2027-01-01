#!/bin/bash
# ============================================================================
# install_deps.sh - liteethercat / litexcnc icin apt bagimliliklari
# ============================================================================
# Iki yol (litexcnc UDP + liteec EtherCAT) icin ORTAK bagimliliklar:
#   - linuxcnc-uspace + linuxcnc-uspace-dev : halcompile, /usr/include/linuxcnc
#   - build-essential                        : gcc, make
#   - python3-venv, python3-pip              : LiteX toolchain venv
#   - python3-pytest                         : tests/ (179 test)
#   - linux-headers-$(uname -r)              : IgH EtherCAT DKMS modulu
#   - python3-serial                         : seri test araclari (opsiyonel)
#
# Kullanim:
#   sudo ./scripts/install_deps.sh
#   sudo ./scripts/install_deps.sh --dry-run     # sadece ne kurulacagini goster
#
# Not: Bu script SADECE apt paketlerini kurar. EtherCAT master, LiteX venv,
#      udev kurallari ve bilesen derleme ayri adimlardir (bkz. docs/KURULUM.md).
#
# Lisans: GPL-3.0
# ============================================================================

set -u
export LC_ALL=C

DRY_RUN=0
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
        *) echo "Bilinmeyen arguman: $1"; exit 1 ;;
    esac
done

line() { echo "============================================================"; }
step() { echo ""; echo "------------------------------------------------------------"; echo " $1"; echo "------------------------------------------------------------"; }

KVER="$(uname -r)"

# Kurulacak paketler (sirali: once cekirdek basliklari, sonra linuxcnc)
PKGS=(
    build-essential
    "linux-headers-$KVER"
    linuxcnc-uspace
    linuxcnc-uspace-dev
    python3-venv
    python3-pip
    python3-pytest
    python3-serial
)

line
echo " liteethercat / litexcnc - apt bagimliliklari"
line
echo "  OS     : $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-?}")"
echo "  Kernel : $KVER"
echo "  Paket  : ${#PKGS[@]} adet"
line

if [ "$DRY_RUN" -eq 1 ]; then
    echo ""
    echo "KURULACAK PAKETLER (dry-run, hicbir sey kurulmadi):"
    for p in "${PKGS[@]}"; do echo "  - $p"; done
    exit 0
fi

# --- root kontrolu ---
if [ "$(id -u)" -ne 0 ]; then
    echo "HATA: Bu script root (sudo) ile calistirilmalidir."
    echo "      sudo $0"
    exit 1
fi

# ---------------------------------------------------------------------------
# ADIM 1: Eksik paketleri bul
# ---------------------------------------------------------------------------
# NEDEN: Zaten kurulu paketleri tekrar kurmamak icin dpkg -s ile kontrol.
step "[1/3] Eksik paketlerin tespiti"
MISSING=()
for p in "${PKGS[@]}"; do
    if dpkg -s "$p" >/dev/null 2>&1; then
        echo "  VAR  : $p"
    else
        echo "  EKSIK: $p"
        MISSING+=("$p")
    fi
done

if [ "${#MISSING[@]}" -eq 0 ]; then
    echo ""
    echo "Tum paketler zaten kurulu. Yapilacak bir sey yok."
    exit 0
fi

# ---------------------------------------------------------------------------
# ADIM 2: apt update + install
# ---------------------------------------------------------------------------
step "[2/3] apt-get update + install (${#MISSING[@]} paket)"
apt-get update -qq || {
    echo "HATA: apt-get update basarisiz."
    exit 1
}
DEBIAN_FRONTEND=noninteractive apt-get install -y "${MISSING[@]}" || {
    echo "HATA: apt-get install basarisiz."
    echo "      Eksik kalan paketleri elle kurun: apt install ${MISSING[*]}"
    exit 1
}

# ---------------------------------------------------------------------------
# ADIM 3: Dogrulama
# ---------------------------------------------------------------------------
step "[3/3] Dogrulama"
FAIL=0
for cmd in gcc make halcompile python3; do
    if command -v "$cmd" >/dev/null 2>&1; then
        echo "  OK  : $cmd -> $(command -v "$cmd")"
    else
        echo "  EKSIK: $cmd bulunamadi"
        FAIL=1
    fi
done
if [ -d /usr/include/linuxcnc ]; then
    echo "  OK  : /usr/include/linuxcnc"
else
    echo "  EKSIK: /usr/include/linuxcnc (linuxcnc-uspace-dev)"
    FAIL=1
fi

echo ""
if [ "$FAIL" -eq 0 ]; then
    line
    echo " TAMAM - apt bagimliliklari hazir"
    line
    echo ""
    echo "Sonraki adim:"
    echo "  sudo ./scripts/install_udev.sh      # udev + realtime izinleri"
    echo "  ./scripts/check_env.sh              # ortam kontrolu (make doctor)"
    exit 0
fi
echo "UYARI: bazi araclar eksik (yukarida EKSIK satirlari)."
exit 1
