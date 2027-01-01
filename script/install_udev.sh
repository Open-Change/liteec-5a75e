#!/bin/bash
# ============================================================================
# install_udev.sh - udev kurallari + realtime izinleri (sudo)
# ============================================================================
# Kurar:
#   1) /etc/udev/rules.d/99-dirtyjtag.rules
#        DirtyJTAG (1209:c0ca) -> MODE 0666 (openFPGALoader sudo'suz erisir)
#   2) /etc/udev/rules.d/99-openfpgaloader.rules
#        FTDI (0403:6010) + DirtyJTAG alternatif (1d50:60e8) -> MODE 0666
#   3) /etc/security/limits.d/99-linuxcnc-realtime.conf
#        rtprio 99 + memlock unlimited (LinuxCNC realtime thread'leri icin)
#
# Kullanim:
#   sudo ./scripts/install_udev.sh
#   sudo ./scripts/install_udev.sh --dry-run
#
# Not: limits.conf degisikligi YENI OTURUMDA gecerli olur (logout/login).
#      EtherCAT grubu (usermod -aG ethercat) install_ethercat_master.sh'de.
#
# Lisans: GPL-3.0
# ============================================================================

set -u
export LC_ALL=C

DRY_RUN=0
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) echo "Bilinmeyen arguman: $1"; exit 1 ;;
    esac
done

line() { echo "============================================================"; }
step() { echo ""; echo "------------------------------------------------------------"; echo " $1"; echo "------------------------------------------------------------"; }

RULES_DIR="/etc/udev/rules.d"
LIMITS_DIR="/etc/security/limits.d"
DIRTYJTAG_RULE="$RULES_DIR/99-dirtyjtag.rules"
OPENFPGA_RULE="$RULES_DIR/99-openfpgaloader.rules"
LIMITS_FILE="$LIMITS_DIR/99-linuxcnc-realtime.conf"

line
echo " udev kurallari + realtime izinleri"
line
echo "  Kurallar : $DIRTYJTAG_RULE"
echo "             $OPENFPGA_RULE"
echo "  Limitler : $LIMITS_FILE"
line

if [ "$DRY_RUN" -eq 1 ]; then
    echo ""
    echo "--- 99-dirtyjtag.rules ---"
    echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="1209", ATTR{idProduct}=="c0ca", MODE="0666"'
    echo ""
    echo "--- 99-openfpgaloader.rules ---"
    echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="0403", ATTR{idProduct}=="6010", MODE="0666"'
    echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="1d50", ATTR{idProduct}=="60e8", MODE="0666"'
    echo ""
    echo "--- 99-linuxcnc-realtime.conf ---"
    echo '@realtime - rtprio 99'
    echo '@realtime - memlock unlimited'
    echo ""
    echo "(dry-run: hicbir dosya yazilmadi)"
    exit 0
fi

# --- root kontrolu ---
if [ "$(id -u)" -ne 0 ]; then
    echo "HATA: Bu script root (sudo) ile calistirilmalidir."
    echo "      sudo $0"
    exit 1
fi

# ---------------------------------------------------------------------------
# ADIM 1: DirtyJTAG udev kurali
# ---------------------------------------------------------------------------
# NEDEN: openFPGALoader USB JTAG'e erismek icin root ister; 0666 ile
#        sudo'suz calisir (flash_bitstream.sh sudo onerir ama gerekmez).
step "[1/4] DirtyJTAG udev kurali"
if [ -f "$DIRTYJTAG_RULE" ] && grep -q '1209.*c0ca' "$DIRTYJTAG_RULE"; then
    echo "  VAR  : $DIRTYJTAG_RULE (1209:c0ca zaten tanimli)"
else
    cat > "$DIRTYJTAG_RULE" <<'EOF'
# DirtyJTAG (Colorlight 5A-75E programlama) - 2026-12-26
SUBSYSTEM=="usb", ATTR{idVendor}=="1209", ATTR{idProduct}=="c0ca", MODE="0666"
EOF
    echo "  YAZILDI: $DIRTYJTAG_RULE"
fi

# ---------------------------------------------------------------------------
# ADIM 2: openFPGALoader alternatif JTAG cihazlari
# ---------------------------------------------------------------------------
step "[2/4] openFPGALoader alternatif cihaz kurallari"
if [ -f "$OPENFPGA_RULE" ]; then
    echo "  VAR  : $OPENFPGA_RULE"
else
    cat > "$OPENFPGA_RULE" <<'EOF'
# openFPGALoader - FTDI (0403:6010) + DirtyJTAG alternatif (1d50:60e8)
SUBSYSTEM=="usb", ATTR{idVendor}=="0403", ATTR{idProduct}=="6010", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="1d50", ATTR{idProduct}=="60e8", MODE="0666"
EOF
    echo "  YAZILDI: $OPENFPGA_RULE"
fi

# ---------------------------------------------------------------------------
# ADIM 3: realtime izinleri (limits.conf)
# ---------------------------------------------------------------------------
# NEDEN: LinuxCNC realtime thread'leri rtprio + memlock ister. Bu PC'de
#        limits.d altinda sadece coredump ayari vardi -> EKSIKTI.
step "[3/4] realtime izinleri (limits.d)"
if [ -f "$LIMITS_FILE" ]; then
    echo "  VAR  : $LIMITS_FILE"
else
    # 'realtime' grubu yoksa olustur (LinuxCNC standart grubu)
    if ! getent group realtime >/dev/null 2>&1; then
        groupadd -r realtime 2>/dev/null || true
        echo "  GRUP : 'realtime' grubu olusturuldu"
    fi
    cat > "$LIMITS_FILE" <<'EOF'
# LinuxCNC realtime izinleri - 2026-12-26
# (Yeni oturumda gecerli: logout/login veya newgrp realtime)
@realtime - rtprio 99
@realtime - memlock unlimited
EOF
    echo "  YAZILDI: $LIMITS_FILE"
    echo ""
    echo "  NOT: Kullanici 'realtime' grubuna eklenmeli:"
    echo "       sudo usermod -aG realtime $SUDO_USER"
fi

# ---------------------------------------------------------------------------
# ADIM 4: udev reload + dogrulama
# ---------------------------------------------------------------------------
step "[4/4] udev reload + dogrulama"
udevadm control --reload-rules 2>/dev/null || echo "  UYARI: udevadm reload basarisiz"
udevadm trigger --subsystem-match=usb 2>/dev/null || true
echo "  OK  : udev kurallari yeniden yuklendi"

echo ""
echo "Dosya durumu:"
for f in "$DIRTYJTAG_RULE" "$OPENFPGA_RULE" "$LIMITS_FILE"; do
    if [ -f "$f" ]; then
        echo "  OK  : $f"
    else
        echo "  EKSIK: $f"
    fi
done

line
echo " TAMAM - udev + realtime izinleri hazir"
line
echo ""
echo "Sonraki adim:"
echo "  ./scripts/check_env.sh          # ortam kontrolu (make doctor)"
echo "  (limits.conf icin: logout/login gerekli)"
exit 0
