#!/bin/bash
# ============================================================================
# check_env.sh - liteethercat / litexcnc ortam ve bagimlilik kontrolu (doctor)
# ============================================================================
# Kurulumun eksiklerini raporlar. HICBIR SEY DEGISTIRMEZ (salt okunur).
#
# Kullanim:
#   ./scripts/check_env.sh            # tam rapor
#   ./scripts/check_env.sh --quiet    # sadece EKSIK/UYARI satirlari
#
# Cikis kodu: 0 = kritik eksik yok, 1 = kritik eksik var.
#
# Lisans: GPL-3.0
# ============================================================================

set -u
export LC_ALL=C

QUIET=0
while [ $# -gt 0 ]; do
    case "$1" in
        --quiet) QUIET=1; shift ;;
        -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
        *) echo "Bilinmeyen arguman: $1"; exit 1 ;;
    esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODDIR="/usr/lib/linuxcnc/modules"
KVER="$(uname -r)"

OK=0; WARN=0; FAIL=0

line() { echo "============================================================"; }
sec()  { echo ""; echo "--- $1 ---"; }

ok()   { OK=$((OK+1));   [ "$QUIET" -eq 1 ] || printf '  [OK]    %-28s %s\n' "$1" "${2:-}"; }
warn() { WARN=$((WARN+1)); printf '  [UYARI] %-28s %s\n' "$1" "${2:-}"; }
fail() { FAIL=$((FAIL+1)); printf '  [EKSIK] %-28s %s\n' "$1" "${2:-}"; }

cmd_check() {
    if command -v "$1" >/dev/null 2>&1; then
        ok "$2" "$(command -v "$1")"
    else
        fail "$2" "'$1' bulunamadi"
    fi
}

mod_check() {
    if [ -f "$MODDIR/$1" ]; then
        ok "$2" "$MODDIR/$1"
    else
        fail "$2" "$MODDIR/$1 yok"
    fi
}

line
echo " liteethercat / litexcnc - ortam kontrolu (doctor)"
line
echo "  Proje  : $ROOT"
echo "  OS     : $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-?}")"
echo "  Kernel : $KVER"
line

# ---------------------------------------------------------------------------
sec "1) Temel araclar"
# ---------------------------------------------------------------------------
cmd_check gcc        "gcc"
cmd_check make       "make"
cmd_check python3    "python3"
cmd_check halcompile "halcompile"
if python3 -c 'import pytest' 2>/dev/null; then
    ok "pytest" "$(python3 -c 'import pytest;print(pytest.__version__)' 2>/dev/null)"
else
    warn "pytest" "yok (tests/ calismaz: apt install python3-pytest)"
fi

# ---------------------------------------------------------------------------
sec "2) LinuxCNC"
# ---------------------------------------------------------------------------
if [ -d /usr/include/linuxcnc ]; then
    ok "/usr/include/linuxcnc" "linuxcnc-uspace-dev"
else
    fail "/usr/include/linuxcnc" "linuxcnc-uspace-dev kurulu degil"
fi
if command -v linuxcnc >/dev/null 2>&1; then
    ok "linuxcnc" "$(command -v linuxcnc)"
else
    fail "linuxcnc" "linuxcnc-uspace kurulu degil"
fi

# ---------------------------------------------------------------------------
sec "3) EtherCAT (liteec yolu)"
# ---------------------------------------------------------------------------
if [ -f /usr/include/ecrt.h ]; then
    ok "/usr/include/ecrt.h" "libethercat-dev"
else
    warn "/usr/include/ecrt.h" "yok -> make ecrt calismaz (make install-ethercat)"
fi
if command -v ethercat >/dev/null 2>&1; then
    ok "ethercat komutu" "$(command -v ethercat)"
else
    warn "ethercat komutu" "yok (make install-ethercat)"
fi
if [ -e /dev/EtherCAT0 ]; then
    ok "/dev/EtherCAT0" "master yuklu"
else
    warn "/dev/EtherCAT0" "yok -> sudo systemctl start ethercat"
fi
if getent group ethercat >/dev/null 2>&1; then
    if id -nG "${SUDO_USER:-$USER}" 2>/dev/null | grep -qw ethercat; then
        ok "ethercat grubu" "kullanici uye"
    else
        warn "ethercat grubu" "kullanici uye DEGIL: sudo usermod -aG ethercat $USER"
    fi
else
    warn "ethercat grubu" "grup yok (make install-ethercat olusturur)"
fi

# ---------------------------------------------------------------------------
sec "4) LiteX toolchain (bitstream derleme)"
# ---------------------------------------------------------------------------
if [ -d "$HOME/.litex-venv" ]; then
    ok "litex venv" "$HOME/.litex-venv"
elif [ -d "/home/tevfik/Masaüstü/litex/litex134/venv" ]; then
    ok "litex venv" "/home/tevfik/Masaüstü/litex/litex134/venv"
else
    warn "litex venv" "yok -> ./scripts/install_litex_toolchain.sh"
fi
if [ -x "/home/tevfik/toolchain/oss-cad-suite/bin/yosys" ]; then
    ok "oss-cad-suite" "/home/tevfik/toolchain/oss-cad-suite/bin"
else
    warn "oss-cad-suite" "yosys bulunamadi (bitstream derlenemez)"
fi
if [ -x "/home/tevfik/toolchain/oss-cad-suite/bin/openFPGALoader" ] \
   || command -v openFPGALoader >/dev/null 2>&1; then
    ok "openFPGALoader" "mevcut"
else
    warn "openFPGALoader" "yok -> bitstream yuklenemez"
fi

# ---------------------------------------------------------------------------
sec "5) udev + realtime izinleri"
# ---------------------------------------------------------------------------
if [ -f /etc/udev/rules.d/99-dirtyjtag.rules ]; then
    ok "99-dirtyjtag.rules" "1209:c0ca"
else
    warn "99-dirtyjtag.rules" "yok -> sudo ./scripts/install_udev.sh"
fi
if [ -f /etc/udev/rules.d/99-openfpgaloader.rules ]; then
    ok "99-openfpgaloader.rules" "mevcut"
else
    warn "99-openfpgaloader.rules" "yok -> sudo ./scripts/install_udev.sh"
fi
if grep -qsE '^[^#]*rtprio' /etc/security/limits.d/*.conf /etc/security/limits.conf; then
    ok "limits rtprio" "tanimli"
else
    warn "limits rtprio" "yok -> sudo ./scripts/install_udev.sh"
fi
if grep -qsE '^[^#]*memlock' /etc/security/limits.d/*.conf /etc/security/limits.conf; then
    ok "limits memlock" "tanimli"
else
    warn "limits memlock" "yok -> sudo ./scripts/install_udev.sh"
fi

# ---------------------------------------------------------------------------
sec "6) HAL modulleri (kurulu .so)"
# ---------------------------------------------------------------------------
if [ -f "$MODDIR/liteec.so" ]; then
    if strings "$MODDIR/liteec.so" 2>/dev/null | grep -qi 'ecrt'; then
        ok "liteec.so" "ecrt backend (gercek EtherCAT)"
    else
        ok "liteec.so" "sim backend (EtherCAT icin: make build-ecrt)"
    fi
else
    warn "liteec.so" "yok -> make install (sim) / make build-ecrt (ecrt)"
fi
mod_check litexcnc.so         "litexcnc.so (UDP yolu)"
mod_check litexcnc_eth.so     "litexcnc_eth.so"
mod_check litexcnc_stepgen.so "litexcnc_stepgen.so"
mod_check litexcnc_pwm.so     "litexcnc_pwm.so"
mod_check litexcnc_gpio.so    "litexcnc_gpio.so"
mod_check litexcnc_encoder.so "litexcnc_encoder.so"
mod_check udp.so              "udp.so (linuxcncUDP)"
mod_check acilstop.so         "acilstop.so"
# 2026-12-27 EKLEME: serialterm (userspace seri terminal) -> /usr/bin/serialterm
if [ -x /usr/bin/serialterm ]; then
    ok "serialterm" "/usr/bin/serialterm (userspace seri terminal)"
elif [ -f "$ROOT/src/serialterm.comp" ]; then
    warn "serialterm" "kurulu degil -> make install-serialterm (veya setup.sh)"
else
    warn "serialterm" "src/serialterm.comp yok"
fi

# ---------------------------------------------------------------------------
sec "7) Donanim / cekirdek"
# ---------------------------------------------------------------------------
if uname -v 2>/dev/null | grep -qi 'PREEMPT_RT'; then
    ok "PREEMPT_RT kernel" "realtime"
else
    warn "PREEMPT_RT kernel" "bu kernel RT degil (jitter artabilir)"
fi
if [ -d "/usr/src/linux-headers-$KVER" ]; then
    ok "kernel headers" "/usr/src/linux-headers-$KVER"
else
    warn "kernel headers" "yok -> EtherCAT DKMS derlenemez"
fi
if command -v lsusb >/dev/null 2>&1; then
    if lsusb | grep -qi '1209:c0ca'; then
        ok "DirtyJTAG USB" "bagli (1209:c0ca)"
    else
        warn "DirtyJTAG USB" "gorunmuyor (kart bagli mi?)"
    fi
fi
IFACE_CHK="${IFACE:-enp3s0}"
if ip link show "$IFACE_CHK" >/dev/null 2>&1; then
    ok "$IFACE_CHK" "ag arayuzu mevcut"
else
    # enp3s0 yoksa: kablosuz/ethernet arayuzu var mi? (EtherCAT master
    # kablolu arayuz ister; kablosuz ile calismaz)
    ALT="$(ip -o link show 2>/dev/null | awk -F': ' '{print $2}' \
           | grep -vE '^(lo|wl)' | head -1)"
    if [ -n "$ALT" ]; then
        warn "$IFACE_CHK" "yok; alternatif: $ALT (IFACE=$ALT make ...)"
    else
        warn "$IFACE_CHK" "yok (kablolu arayuz yok; IFACE env ile belirtin)"
    fi
fi

# ---------------------------------------------------------------------------
line
echo " OZET: OK=$OK  UYARI=$WARN  EKSIK=$FAIL"
line
if [ "$FAIL" -eq 0 ]; then
    echo " Kritik eksik yok."
    exit 0
fi
echo " Kritik eksikler var (yukarida [EKSIK] satirlari)."
echo " Kurulum: docs/KURULUM.md  veya  sudo ./scripts/setup.sh"
exit 1
