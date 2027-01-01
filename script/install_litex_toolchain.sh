#!/bin/bash
# ============================================================================
# install_litex_toolchain.sh - liteethercat bitstream derlemek icin LiteX kur
# ============================================================================
# liteethercat (EtherCAT slave FPGA tasarimi) Migen/LiteX ile yazilmistir.
# Bitstream derlemek icin migen, litex, liteeth, litex-boards gerekir.
#
# Debian 13 (PEP 668) sistem Python'una pip kurulumunu engeller. Bu yuzden
# bir Python venv olusturup paketleri oraya kurariz.
#
# Kullanim:
#   ./scripts/install_litex_toolchain.sh
#
# Kurulum sonrasi:
#   source ~/.litex-venv/bin/activate
#   cd liteethercat && python3 ethercat_soc.py --build
#
# Lisans: GPL-3.0
# ============================================================================

set -u
export LC_ALL=C

VENV="${LITEX_VENV:-$HOME/.litex-venv}"
OSS_BIN="/home/tevfik/toolchain/oss-cad-suite/bin"

line() { echo "============================================================"; }
step() { echo ""; echo "------------------------------------------------------------"; echo " $1"; echo "------------------------------------------------------------"; }

line
echo " LiteX Toolchain KURULUMU (liteethercat bitstream icin)"
line
echo "  venv : $VENV"
line

# ---------------------------------------------------------------------------
# ADIM 1: python3-venv kurulu mu?
# ---------------------------------------------------------------------------
# NEDEN: venv olusturmak icin python3-venv paketi gerekir.
step "[1/5] python3-venv kontrolu"
if python3 -c 'import venv' 2>/dev/null; then
    echo "  OK  : venv modulu mevcut"
else
    echo "  EKSIK: python3-venv yok. Kuruluyor (sudo gerekir)..."
    sudo apt-get update -qq
    sudo apt-get install -y python3-venv python3-pip || {
        echo "  HATA: python3-venv kurulamadi."
        exit 1
    }
fi

# ---------------------------------------------------------------------------
# ADIM 2: venv olustur
# ---------------------------------------------------------------------------
# NEDEN: PEP 668 nedeniyle sistem Python'una kurulum yapilamaz; venv izole
#        ortam saglar.
step "[2/5] Python venv olusturuluyor ($VENV)"
if [ -d "$VENV" ]; then
    echo "  OK  : venv zaten var ($VENV)"
else
    python3 -m venv "$VENV" || {
        echo "  HATA: venv olusturulamadi."
        exit 1
    }
    echo "  OK  : venv olusturuldu"
fi

# ---------------------------------------------------------------------------
# ADIM 3: pip guncelle + paketleri kur
# ---------------------------------------------------------------------------
# NEDEN: migen/litex/liteeth/litex-boards, liteethercat'in bagimliliklaridir.
step "[3/5] LiteX paketleri kuruluyor (venv icine)"
# shellcheck disable=SC1091
. "$VENV/bin/activate"
pip install --upgrade pip -q
pip install migen litex liteeth litex-boards || {
    echo "  HATA: paket kurulumu basarisiz."
    exit 1
}
echo "  OK  : migen, litex, liteeth, litex-boards kuruldu"

# ---------------------------------------------------------------------------
# ADIM 4: OSS CAD Suite (yosys/nextpnr/ecppack) kontrolu
# ---------------------------------------------------------------------------
# NEDEN: Bitstream sentezi icin yosys/nextpnr-ecp5/ecppack gerekir.
step "[4/5] OSS CAD Suite kontrolu"
if [ -x "$OSS_BIN/yosys" ] && [ -x "$OSS_BIN/nextpnr-ecp5" ] && [ -x "$OSS_BIN/ecppack" ]; then
    echo "  OK  : yosys, nextpnr-ecp5, ecppack mevcut ($OSS_BIN)"
else
    echo "  EKSIK: OSS CAD Suite araclari yok ($OSS_BIN)."
    echo "         Indir: https://github.com/YosysHQ/oss-cad-suite-build/releases"
    echo "         veya: sudo apt install yosys nextpnr-ecp5"
fi

# ---------------------------------------------------------------------------
# ADIM 5: Dogrulama
# ---------------------------------------------------------------------------
step "[5/5] Dogrulama"
python3 -c 'import migen; print("  OK  : migen", migen.__version__ if hasattr(migen,"__version__") else "")' 2>&1
python3 -c 'import litex; print("  OK  : litex")' 2>&1
python3 -c 'import liteeth; print("  OK  : liteeth")' 2>&1
python3 -c 'import litex_boards; print("  OK  : litex_boards")' 2>&1

line
echo " KURULUM TAMAMLANDI"
line
echo ""
echo "  Kullanim (her yeni terminalde):"
echo "    source $VENV/bin/activate"
echo "    export PATH=$OSS_BIN:\$PATH"
echo "    cd /home/tevfik/Masaüstü/ethercatSlave/liteethercat"
echo "    python3 ethercat_soc.py --build"
echo ""
echo "  NOT: liteethercat'te SII binary eksik (siitool/examples/)."
echo "       Build icin once SII binary uretmeniz veya fallback eklemeniz"
echo "       gerekebilir (bkz. ETHERCAT-TEST-ANALIZ.md Neden 4)."
line
exit 0
