#!/usr/bin/env bash
# ============================================================================
# install.sh - EtherCAT Slave (Colorlight 5A-75E) tek komut kurulum
# ============================================================================
# Kullanim:
#   ./script/install.sh              # tam kurulum (arac zinciri + master + surucu)
#   ./script/install.sh --check      # sadece ortami kontrol et (kurulum yapmaz)
#   ./script/install.sh --driver     # sadece liteec HAL bilesenini derle
#   ./script/install.sh --help
#
# Ne yapar:
#   1) Sistem paketleri (install_deps.sh)
#   2) LiteX + OSS CAD Suite (install_litex_toolchain.sh)
#   3) IgH EtherCAT master (install_ethercat_master.sh)
#   4) udev kurallari (install_udev.sh)
#   5) liteec HAL bileseni (build_liteec_ecrt.sh)
#   6) Ortam kontrolu (check_env.sh)
#
# Kurulum sonrasi:
#   ./script/build_pin_json.sh config/pin.json --build   # firmware derle
#   ./script/flash_bitstream.sh --bit build/<x>.bit      # karta yukle
#   ./script/restart_linuxcnc.sh                         # master + LinuxCNC
# ============================================================================
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/script"
MODE="full"

while [ $# -gt 0 ]; do
    case "$1" in
        --check)  MODE="check"; shift ;;
        --driver) MODE="driver"; shift ;;
        -h|--help)
            sed -n '2,26p' "$0"; exit 0 ;;
        *) echo "Bilinmeyen arguman: $1"; exit 1 ;;
    esac
done

echo "============================================================"
echo " EtherCAT Slave - kurulum"
echo "============================================================"
echo "  Dizin : $ROOT"
echo "  Mod   : $MODE"
echo "============================================================"

# ---------------------------------------------------------------- yardimci
adim() { echo ""; echo ">>> $*"; }
hata() { echo "HATA: $*" >&2; }

# ---------------------------------------------------------------- --check
if [ "$MODE" = "check" ]; then
    adim "Ortam kontrolu"
    if [ -x "$S/check_env.sh" ]; then
        "$S/check_env.sh"
    else
        hata "script/check_env.sh bulunamadi"
        exit 1
    fi
    exit $?
fi

# ---------------------------------------------------------------- --driver
if [ "$MODE" = "driver" ]; then
    adim "liteec HAL bileseni derleniyor"
    if [ -x "$S/build_liteec_ecrt.sh" ]; then
        "$S/build_liteec_ecrt.sh"
    else
        hata "script/build_liteec_ecrt.sh bulunamadi"
        exit 1
    fi
    exit $?
fi

# ---------------------------------------------------------------- tam kurulum
RC=0

adim "1/6 Sistem paketleri"
if [ -x "$S/install_deps.sh" ]; then
    "$S/install_deps.sh" || { hata "install_deps.sh basarisiz"; RC=1; }
else
    echo "  ATLANDI (script/install_deps.sh yok)"
fi

adim "2/6 LiteX + OSS CAD Suite"
if [ -x "$S/install_litex_toolchain.sh" ]; then
    "$S/install_litex_toolchain.sh" || { hata "install_litex_toolchain.sh basarisiz"; RC=1; }
else
    echo "  ATLANDI (script/install_litex_toolchain.sh yok)"
fi

adim "3/6 IgH EtherCAT master"
if [ -x "$S/install_ethercat_master.sh" ]; then
    "$S/install_ethercat_master.sh" || { hata "install_ethercat_master.sh basarisiz"; RC=1; }
else
    echo "  ATLANDI (script/install_ethercat_master.sh yok)"
fi

adim "4/6 udev kurallari"
if [ -x "$S/install_udev.sh" ]; then
    "$S/install_udev.sh" || { hata "install_udev.sh basarisiz"; RC=1; }
else
    echo "  ATLANDI (script/install_udev.sh yok)"
fi

adim "5/6 liteec HAL bileseni"
if [ -x "$S/build_liteec_ecrt.sh" ]; then
    "$S/build_liteec_ecrt.sh" || { hata "build_liteec_ecrt.sh basarisiz"; RC=1; }
else
    echo "  ATLANDI (script/build_liteec_ecrt.sh yok)"
fi

adim "6/6 Ortam kontrolu"
if [ -x "$S/check_env.sh" ]; then
    "$S/check_env.sh" || RC=1
else
    echo "  ATLANDI (script/check_env.sh yok)"
fi

echo ""
echo "============================================================"
if [ "$RC" -eq 0 ]; then
    echo " KURULUM TAMAM"
    echo "============================================================"
    echo ""
    echo "Sonraki adimlar:"
    echo "  1) Yapilandirmayi dogrula:"
    echo "       ./script/build_pin_json.sh config/pin.json --check"
    echo "  2) Firmware derle (~26 dk):"
    echo "       ./script/build_pin_json.sh config/pin.json --build"
    echo "  3) Bitstream'i karta yukle (SRAM, 500 kHz):"
    echo "       ./script/flash_bitstream.sh --bit build/<bitstream>.bit"
    echo "  4) Master + LinuxCNC baslat:"
    echo "       ./script/restart_linuxcnc.sh"
    echo "  5) Dogrula:"
    echo "       halcmd -s getp liteec.op-state      # 27 beklenir"
else
    echo " KURULUM TAMAMLANMADI (bazi adimlar basarisiz)"
    echo "============================================================"
    echo "  Ayrintili kontrol: ./script/check_env.sh"
fi
exit $RC
