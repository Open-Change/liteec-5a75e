#!/usr/bin/env bash
# ============================================================================
# build_pin_json.sh - pin.json'dan FPGA bitstream derle (LiteX-CNC tarzi)
# ============================================================================
# LiteX-CNC referansi:
#   litexcnc build_firmware "<config.json>" --build
# Bu projede karsiligi:
#   ./scripts/build_pin_json.sh config/pin.json --build
#
# Kullanim:
#   ./scripts/build_pin_json.sh                          # config/pin.json + derle
#   ./scripts/build_pin_json.sh config/pin.json          # ayni (acik yol)
#   ./scripts/build_pin_json.sh config/pin.json --check  # sadece dogrula (derleme YOK)
#   ./scripts/build_pin_json.sh config/pin.json --build  # dogrula + derle
#   ./scripts/build_pin_json.sh --help
#
# Ne yapar (sira):
#   1) pin.json dogrula  (scripts/pin_json_check.py)  -> FAIL ise DUR
#   2) pin tablosunu senkronize et (pin_inventory_sync + gen_pin_tables)
#   3) venv + oss-cad-suite PATH + ZORUNLU env degiskenleri
#   4) python3 ethercat_soc.py --build   (PIN_JSON=<dosya>)
#   5) timing FINAL raporu (eth_clocks0_rx >= 125 MHz) + bitstream arsivle
#
# ZORUNLU env (K3 dersi):
#   PHY_1000M=1  FIFO_DEPTH=1024  DEBUG_PINS_ENABLE=0  NEXTPNR_SEED=3
#   SERIAL_TERM_ENABLE=1  (UARTBone icin: UARTBONE_ENABLE=1 SERIAL_TERM_ENABLE=0)
#
# Sure: ~21 dk (yosys + nextpnr). Derleme sirasinda LinuxCNC + master
# KAPATILMALI (load 9.85 -> build hizlanir).
#
# Lisans: GPL-3.0
# ============================================================================
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="/home/tevfik/Masaüstü/litex/litex134/venv/bin/activate"
OSS_BIN="/home/tevfik/toolchain/oss-cad-suite/bin"

PIN_JSON="$ROOT/config/pin.json"
DO_BUILD=1
DO_SYNC=1

while [ $# -gt 0 ]; do
    case "$1" in
        --check)  DO_BUILD=0; shift ;;
        --build)  DO_BUILD=1; shift ;;
        --no-sync) DO_SYNC=0; shift ;;
        -h|--help)
            sed -n '2,32p' "$0"
            exit 0 ;;
        -*) echo "Bilinmeyen secenek: $1"; exit 1 ;;
        *)  PIN_JSON="$1"; shift ;;
    esac
done

# goreli yolu ROOT'a gore coz
case "$PIN_JSON" in
    /*) ;;
    *)  PIN_JSON="$ROOT/$PIN_JSON" ;;
esac

echo "============================================================"
echo " pin.json -> FPGA bitstream (LiteX-CNC tarzi)"
echo "============================================================"
echo "  pin.json : $PIN_JSON"
echo "  mod      : $([ "$DO_BUILD" = "1" ] && echo 'DOGRULA + DERLE' || echo 'SADECE DOGRULA (--check)')"
echo "============================================================"

if [ ! -f "$PIN_JSON" ]; then
    echo "HATA: pin.json bulunamadi: $PIN_JSON"
    exit 1
fi

# ---------------------------------------------------------------------------
# 1) DOGRULA (derlemeden ONCE zorunlu)
# ---------------------------------------------------------------------------
echo ""
echo "[1/4] pin.json dogrulama..."
if ! python3 "$ROOT/scripts/pin_json_check.py" "$PIN_JSON"; then
    echo ""
    echo "HATA: pin.json dogrulamasi BASARISIZ -> DERLEME YAPILMADI."
    echo "      Duzelt ve tekrar calistir: $0 $PIN_JSON"
    exit 1
fi

if [ "$DO_BUILD" = "0" ]; then
    echo ""
    echo "--check: dogrulama tamam, derleme YAPILMADI."
    exit 0
fi

# ---------------------------------------------------------------------------
# 2) pin tablosu senkronizasyonu (pin.json -> pin_inventory -> dokuman)
# ---------------------------------------------------------------------------
if [ "$DO_SYNC" = "1" ]; then
    echo ""
    echo "[2/4] pin tablosu senkronizasyonu..."
    python3 "$ROOT/scripts/pin_inventory_sync.py"  | tail -3
    python3 "$ROOT/scripts/gen_pin_tables.py" --write | tail -1
    python3 "$ROOT/scripts/gen_pin_tables.py" --check | tail -1
else
    echo ""
    echo "[2/4] senkronizasyon ATLANDI (--no-sync)"
fi

# ---------------------------------------------------------------------------
# 3) ortam (venv + oss-cad-suite + ZORUNLU env)
# ---------------------------------------------------------------------------
echo ""
echo "[3/4] ortam hazirlaniyor..."
if [ ! -f "$VENV" ]; then
    echo "HATA: venv bulunamadi: $VENV"
    exit 1
fi
# shellcheck disable=SC1090
source "$VENV"
export PATH="$OSS_BIN:$PATH"

export PHY_1000M=1
export FIFO_DEPTH=1024
export DEBUG_PINS_ENABLE=0
export NEXTPNR_SEED=3
export SERIAL_TERM_ENABLE="${SERIAL_TERM_ENABLE:-1}"
export PIN_JSON

echo "  PHY_1000M=$PHY_1000M  FIFO_DEPTH=$FIFO_DEPTH"
echo "  DEBUG_PINS_ENABLE=$DEBUG_PINS_ENABLE  NEXTPNR_SEED=$NEXTPNR_SEED"
echo "  SERIAL_TERM_ENABLE=$SERIAL_TERM_ENABLE  UARTBONE_ENABLE=${UARTBONE_ENABLE:-0}"
echo "  PIN_JSON=$PIN_JSON"

# ---------------------------------------------------------------------------
# 4) DERLE
# ---------------------------------------------------------------------------
echo ""
echo "[4/4] DERLEME basliyor ($(date '+%H:%M:%S')) — ~21 dk"
echo "      (LinuxCNC + master kapali olmali; load dusuk olsun)"
cd "$ROOT/liteethercat" || exit 1
# 2027-01-01: nextpnr timing stdout'a yazar (.rpt = yosys raporu) -> tee ile
# log'a da yaz, timing'i oradan oku.
BUILD_LOG="$ROOT/build/build_pin_json_$(date +%Y%m%d_%H%M).log"
mkdir -p "$ROOT/build"
python3 ethercat_soc.py --build 2>&1 | tee "$BUILD_LOG"
RC=${PIPESTATUS[0]}
echo ""
echo "DERLEME bitti ($(date '+%H:%M:%S')) rc=$RC  (log: $BUILD_LOG)"
if [ $RC -ne 0 ]; then
    echo "HATA: derleme basarisiz (rc=$RC)"
    exit $RC
fi

# ---------------------------------------------------------------------------
# 5) timing + arsiv
# ---------------------------------------------------------------------------
echo ""
echo "--- timing FINAL (eth_clocks0_rx >= 125 MHz olmali) ---"
# nextpnr: PLACEMENT sonrasi ARA rapor FAIL gosterebilir; ROUTING sonrasi
# FINAL rapor PASS olmali (K3 dersi) -> SON 'Max frequency' satirlari alinir.
grep 'Max frequency' "$BUILD_LOG" 2>/dev/null | tail -4

BIT="$ROOT/liteethercat/build_esc/gateware/colorlight_5a_75e.bit"
if [ -f "$BIT" ]; then
    MD5="$(md5sum "$BIT" | cut -c1-8)"
    AD="$(basename "$PIN_JSON" .json)"
    YENI="$ROOT/build/${AD}_seed${NEXTPNR_SEED}_$(date +%Y%m%d)_${MD5}.bit"
    cp "$BIT" "$YENI"
    echo ""
    echo "bitstream arsivlendi: $YENI"
    echo "  boyut: $(stat -c%s "$YENI") bayt · md5: $(md5sum "$YENI" | cut -d' ' -f1)"
    echo ""
    echo "SONRAKI ADIM (flash + test):"
    echo "  ./scripts/flash_bitstream.sh --bit $YENI"
    echo "  ./scripts/restart_linuxcnc.sh"
    echo "  halcmd -s getp liteec.op-state      # 27 beklenir"
fi
exit 0
