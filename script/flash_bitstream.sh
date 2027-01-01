#!/bin/bash
# ============================================================================
# flash_bitstream.sh - Colorlight 5A-75E karta bitstream yukler
# ============================================================================
# Kullanim:
#   sudo ./scripts/flash_bitstream.sh              # SRAM (gecici, onerilen)
#   sudo ./scripts/flash_bitstream.sh --flash      # SPI flash (kalici)
#   sudo ./scripts/flash_bitstream.sh --bit /yol/x.bit
#
# Notlar:
#   - SRAM modu: kart gucu kesilince silinir; test icin en guvenli yol.
#   - Flash modu: kalici; yanlis bitstream karti kullanilamaz hale
#     getirebilir. Ilk denemede SRAM kullanin.
#   - openFPGALoader OSS CAD Suite icinden kullanilir.
#
# Lisans: GPL-3.0
# ============================================================================

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OSS_BIN="/home/tevfik/toolchain/oss-cad-suite/bin"
DEFAULT_BIT="/home/tevfik/Masaüstü/fpgaCNC/FoXCNC_5a-75e_v8.2_ServoTestDifferan/gateware/colorlight_5a_75e.bit"

BIT="$DEFAULT_BIT"
MODE="sram"

while [ $# -gt 0 ]; do
    case "$1" in
        --flash) MODE="flash"; shift ;;
        --bit)   BIT="$2"; shift 2 ;;
        -h|--help)
            sed -n '2,20p' "$0"
            exit 0 ;;
        *) echo "Bilinmeyen arguman: $1"; exit 1 ;;
    esac
done

# openFPGALoader bul
if [ -x "$OSS_BIN/openFPGALoader" ]; then
    LOADER="$OSS_BIN/openFPGALoader"
elif command -v openFPGALoader >/dev/null 2>&1; then
    LOADER="$(command -v openFPGALoader)"
else
    echo "HATA: openFPGALoader bulunamadi."
    echo "  Beklenen: $OSS_BIN/openFPGALoader"
    echo "  Kurulum: OSS CAD Suite veya 'apt install openfpgaloader'"
    exit 1
fi

if [ ! -f "$BIT" ]; then
    echo "HATA: bitstream bulunamadi: $BIT"
    exit 1
fi

echo "============================================================"
echo " Colorlight 5A-75E programlama"
echo "============================================================"
echo "  Loader   : $LOADER"
echo "  Bitstream: $BIT"
echo "  Boyut    : $(stat -c%s "$BIT") bayt"
echo "  MD5      : $(md5sum "$BIT" | cut -d' ' -f1)"
echo "  Mod      : $MODE"
echo "============================================================"

if [ "$(id -u)" -ne 0 ]; then
    echo "UYARI: root degilsiniz; USB erisimi icin sudo gerekebilir."
fi

# USB cihazi gorunuyor mu?
if command -v lsusb >/dev/null 2>&1; then
    if lsusb | grep -qi '1d50:60e8\|1209:c0ca\|0403:6010'; then
        echo "USB JTAG cihazi bulundu."
    else
        echo "UYARI: bilinen JTAG USB cihazi gorunmuyor."
        echo "       Kartin USB'si bagli ve gucu acik mi?"
    fi
fi

if [ "$MODE" = "flash" ]; then
    echo ""
    echo ">>> KALICI FLASH modu secildi."
    echo ">>> Yanlis bitstream karti kullanilamaz hale getirebilir."
    printf "Devam etmek icin 'EVET' yazin: "
    read -r answer
    if [ "$answer" != "EVET" ]; then
        echo "Iptal edildi."
        exit 1
    fi
    CMD=("$LOADER" -c dirtyJtag --freq 500000 -f -v "$BIT")
else
    # NOT (K18, 2027-01-01): DirtyJTAG'de --freq 10000000 GUVENILIR DEGIL
    # ("fails to open device / JTAG init failed" veya bozuk yukleme).
    # Bilinen calisan deger: 500000 (500 kHz). 2027-01-01'de 4 kez
    # dogrulandi (100.00% Done, EXIT=0).
    CMD=("$LOADER" -c dirtyJtag --freq 500000 -v "$BIT")
fi

echo ""
echo "Komut: ${CMD[*]}"
echo ""

"${CMD[@]}"
RC=$?

echo ""
if [ $RC -eq 0 ]; then
    echo "============================================================"
    echo " BASARILI: bitstream yuklendi ($MODE)"
    echo "============================================================"
    echo ""
    echo "Sonraki adim:"
    echo "  1) FPGA'nin aga cevap verdigini dogrula:"
    echo "       ping -c 3 192.168.1.50"
    echo "  2) HAL pinlerini listele:"
    echo "       ./scripts/discover_pins.sh"
    echo "  3) Giris testi:"
    echo "       ./tests/hardware_input_test.sh"
else
    echo "============================================================"
    echo " HATA: yukleme basarisiz (rc=$RC)"
    echo "============================================================"
    echo "Kontrol listesi:"
    echo "  - USB kablo bagli mi? (lsusb)"
    echo "  - Kart gucu acik mi?"
    echo "  - udev kurali gerekli mi? (99-openfpgaloader.rules)"
    echo "  - sudo ile calistirdiniz mi?"
fi

exit $RC
