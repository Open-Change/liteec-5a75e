#!/bin/bash
# ============================================================================
# build_liteec_ecrt.sh - liteec'i ecrt (gercek EtherCAT) backend ile derle
# ============================================================================
# IgH EtherCAT master kurulduktan SONRA calistirilir. liteec.comp'i
# LITEEC_WITH_ECRT=1 ile derler ve sisteme kurar (sudo).
#
# Kullanim:
#   ./scripts/build_liteec_ecrt.sh          # derle (sudo yok)
#   sudo ./scripts/build_liteec_ecrt.sh     # derle + kur
#
# Onkosul: /usr/include/ecrt.h mevcut (libethercat-dev kurulu).
#
# Lisans: GPL-3.0
# ============================================================================

set -u
export LC_ALL=C

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

line() { echo "============================================================"; }

line
echo " liteec - ecrt (gercek EtherCAT) backend derleme"
line

# --- ecrt.h kontrolu ---
if [ ! -f /usr/include/ecrt.h ]; then
    echo "HATA: /usr/include/ecrt.h yok."
    echo "      Once IgH EtherCAT master kurun:"
    echo "        sudo ./scripts/install_ethercat_master.sh"
    exit 1
fi
echo "OK  : /usr/include/ecrt.h mevcut"

# --- ecrt backend ile derle ---
echo ""
echo ">>> make ecrt"
cd "$ROOT"
make ecrt || {
    echo "HATA: 'make ecrt' basarisiz."
    exit 1
}

# --- kurulum (root ise) ---
if [ "$(id -u)" -eq 0 ]; then
    echo ""
    echo ">>> make install (sudo/root)"
    make install || {
        echo "HATA: 'make install' basarisiz."
        exit 1
    }
    echo ""
    echo "OK  : liteec.so ecrt backend ile kuruldu"
    echo "      /usr/lib/linuxcnc/modules/liteec.so"
else
    echo ""
    echo "BILGI: root degilsiniz; kurulum atlandi."
    echo "       Kurmak icin: sudo $0"
fi

line
echo " TAMAM"
line
echo ""
echo "  Dogrulama:"
echo "    strings /usr/lib/linuxcnc/modules/liteec.so | grep -i ecrt"
echo "    (ecrt sembolleri gorunmeli; sim backend degil)"
line
exit 0
