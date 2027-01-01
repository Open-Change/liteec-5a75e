#!/bin/bash
# ============================================================================
# install_ethercat_master.sh - IgH EtherCAT master kurulumu (Debian 13)
# ============================================================================
# Bu script, gercek EtherCAT icin gereken IgH EtherCAT master'i kurar.
# Debian 13 (trixie) resmi depolarindaki paketleri kullanir (kaynaktan
# derlemeye gerek yok).
#
# Kullanim:
#   sudo ./scripts/install_ethercat_master.sh
#   sudo IFACE=enp3s0 ./scripts/install_ethercat_master.sh
#
# Ne kurar:
#   - ethercat-dkms    : cekirdek modulu (DKMS ile derlenir)
#   - ethercat-master  : userspace araclari (ethercat komutu) + servis
#   - libethercat-dev  : ecrt.h (liteec.comp'i ecrt backend ile derlemek icin)
#
# !!! ONEMLI !!!
#   EtherCAT master, secilen ag arayuzunu (varsayilan enp3s0) TAMAMEN ele
#   gecirir: IP adresi kaldirilir, ham Ethernet kullanilir. Bu yuzden
#   litexcnc/Etherbone (192.168.1.50) ile AYNI ANDA calisamaz.
#   EtherCAT testi bitince litexcnc'e donmek icin:
#     sudo systemctl stop ethercat
#     sudo ip addr add 192.168.1.3/24 dev enp3s0
#
# Lisans: GPL-3.0
# ============================================================================

set -u
export LC_ALL=C

IFACE="${IFACE:-enp3s0}"
ECAT_CONF="/etc/ethercat.conf"

line() { echo "============================================================"; }
step() { echo ""; echo "------------------------------------------------------------"; echo " $1"; echo "------------------------------------------------------------"; }

# --- root kontrolu ---
if [ "$(id -u)" -ne 0 ]; then
    echo "HATA: Bu script root (sudo) ile calistirilmalidir."
    echo "      sudo $0"
    exit 1
fi

line
echo " IgH EtherCAT MASTER KURULUMU"
line
echo "  Arayuz : $IFACE"
echo "  OS     : $(. /etc/os-release; echo "$PRETTY_NAME")"
echo "  Kernel : $(uname -r)"
line

# ---------------------------------------------------------------------------
# ADIM 1: Onkosul kontrolu
# ---------------------------------------------------------------------------
# NEDEN: DKMS cekirdek modulu derlemek icin kernel headers + derleyici gerekir.
step "[1/6] Onkosul kontrolu"
KVER="$(uname -r)"
if [ -d "/usr/src/linux-headers-$KVER" ]; then
    echo "  OK  : kernel headers mevcut (/usr/src/linux-headers-$KVER)"
else
    echo "  EKSIK: kernel headers yok. Kuruluyor..."
    apt-get update -qq
    apt-get install -y "linux-headers-$KVER" || {
        echo "  HATA: linux-headers-$KVER kurulamadi."
        exit 1
    }
fi
if [ -d "/sys/class/net/$IFACE" ]; then
    echo "  OK  : ag arayuzu mevcut ($IFACE)"
else
    echo "  UYARI: $IFACE bulunamadi. Mevcut arayuzler:"
    ls /sys/class/net | sed 's/^/          /'
    echo "  IFACE=<arayuz> ile dogru arayuzu belirtin."
    exit 1
fi

# ---------------------------------------------------------------------------
# ADIM 2: Paketleri kur
# ---------------------------------------------------------------------------
# NEDEN: ethercat-dkms modulu, ethercat-master araclari+servisi,
#        libethercat-dev ecrt.h basliklarini saglar.
step "[2/6] EtherCAT paketleri kuruluyor"
apt-get update -qq
apt-get install -y ethercat-dkms ethercat-master libethercat-dev || {
    echo "  HATA: paket kurulumu basarisiz."
    exit 1
}
echo "  OK  : paketler kuruldu"

# ---------------------------------------------------------------------------
# ADIM 3: /etc/ethercat.conf yapilandir
# ---------------------------------------------------------------------------
# NEDEN: Master'in hangi arayuzu ve hangi modulu kullanacagini belirtir.
#        MASTER0_DEVICE = EtherCAT slave'in bagli oldugu arayuz.
#        DEVICE_MODULES = generic (herhangi bir NIC) veya e1000e/r8169 vb.
step "[3/6] /etc/ethercat.conf yapilandiriliyor"
if [ -f "$ECAT_CONF" ]; then
    cp -n "$ECAT_CONF" "$ECAT_CONF.bak" 2>/dev/null || true
    if grep -q '^MASTER0_DEVICE=' "$ECAT_CONF"; then
        sed -i "s|^MASTER0_DEVICE=.*|MASTER0_DEVICE=\"$IFACE\"|" "$ECAT_CONF"
    else
        echo "MASTER0_DEVICE=\"$IFACE\"" >> "$ECAT_CONF"
    fi
    if grep -q '^DEVICE_MODULES=' "$ECAT_CONF"; then
        sed -i 's|^DEVICE_MODULES=.*|DEVICE_MODULES="generic"|' "$ECAT_CONF"
    else
        echo 'DEVICE_MODULES="generic"' >> "$ECAT_CONF"
    fi
    echo "  OK  : $ECAT_CONF guncellendi (MASTER0_DEVICE=$IFACE, generic)"
else
    echo "  UYARI: $ECAT_CONF yok; varsayilan olusturuluyor."
    cat > "$ECAT_CONF" <<EOF
MASTER0_DEVICE="$IFACE"
DEVICE_MODULES="generic"
EOF
    echo "  OK  : $ECAT_CONF olusturuldu"
fi
echo "  --- etkin ayarlar ---"
grep -E '^MASTER0_DEVICE|^DEVICE_MODULES' "$ECAT_CONF" | sed 's/^/    /'

# ---------------------------------------------------------------------------
# ADIM 4: Eski modulleri temizle (servis dogru parametreyle yuklesin)
# ---------------------------------------------------------------------------
# NEDEN: ec_master modulu main_devices parametresiyle yuklenmelidir. Eger
#        modul daha once PARAMETRESIZ yuklenmisse (ornegin elle modprobe),
#        servis onu dogru parametreyle yeniden yukleyemez -> /dev/EtherCAT0
#        OLUSMAZ. Bu yuzden once modulleri bosaltiyoruz; yuklemeyi servis
#        (ethercatctl) main_devices=$IFACE ile yapacak.
step "[4/6] Eski ec_master/ec_generic modulleri temizleniyor"
systemctl stop ethercat 2>/dev/null || true
modprobe -r ec_master 2>/dev/null || true
modprobe -r ec_generic 2>/dev/null || true
if lsmod | grep -q '^ec_master'; then
    echo "  UYARI: ec_master hala yuklu (baska surec kullaniyor olabilir)."
else
    echo "  OK  : moduller temizlendi (servis dogru parametreyle yukleyecek)"
fi

# ---------------------------------------------------------------------------
# ADIM 5: Servisi baslat (modulu main_devices ile yukler)
# ---------------------------------------------------------------------------
# NEDEN: ethercat servisi (ethercatctl) ec_master'i main_devices=$IFACE
#        parametresiyle yukler ve /dev/EtherCAT0 cihazini olusturur.
step "[5/6] ethercat servisi baslatiliyor"
systemctl enable ethercat 2>/dev/null || true
systemctl restart ethercat 2>/dev/null || true
sleep 2
if systemctl is-active --quiet ethercat; then
    echo "  OK  : ethercat servisi aktif"
else
    echo "  UYARI: ethercat servisi aktif degil. Log:"
    journalctl -u ethercat --no-pager -n 15 2>/dev/null | sed 's/^/    /'
fi
# main_devices parametresi dogru mu?
MD=$(cat /sys/module/ec_master/parameters/main_devices 2>/dev/null)
if [ -n "$MD" ]; then
    echo "  OK  : main_devices=$MD"
else
    echo "  UYARI: main_devices BOS -> /dev/EtherCAT0 olusmaz."
    echo "         Servis modulu yukleyemedi. Kontrol:"
    echo "           cat /etc/ethercat.conf"
    echo "           sudo systemctl restart ethercat"
fi


# ---------------------------------------------------------------------------
# ADIM 6: Dogrulama
# ---------------------------------------------------------------------------
# NEDEN: Master'in calistigini ve arayuzu ele gecirdigini dogrular.
step "[6/6] Dogrulama"
echo "  --- /dev/EtherCAT0 ---"
if [ -e /dev/EtherCAT0 ]; then
    echo "    OK  : /dev/EtherCAT0 mevcut"
else
    echo "    EKSIK: /dev/EtherCAT0 yok -> master cihazi olusmadi."
    echo "           main_devices bos olabilir. Cozum:"
    echo "             sudo systemctl stop ethercat"
    echo "             sudo modprobe -r ec_master ec_generic"
    echo "             sudo systemctl start ethercat"
fi
echo ""
echo "  --- ethercat master ---"
ethercat master 2>&1 | sed 's/^/    /' || echo "    (ethercat komutu calismadi)"
echo ""
echo "  --- ethercat slaves ---"
ethercat slaves 2>&1 | sed 's/^/    /' || echo "    (slave yok veya master hazir degil)"
echo ""
echo "  --- ecrt.h (liteec ecrt backend icin) ---"
if [ -f /usr/include/ecrt.h ]; then
    echo "    OK  : /usr/include/ecrt.h mevcut"
else
    echo "    EKSIK: /usr/include/ecrt.h yok (libethercat-dev kurulu mu?)"
fi

line
echo " KURULUM TAMAMLANDI"
line
echo ""
echo "  Sonraki adimlar:"
echo "   1) liteec'i ecrt backend ile derle + kur:"
echo "        cd /home/tevfik/Masaüstü/ethercatSlave"
echo "        make ecrt && sudo make install"
echo "   2) Kartta liteethercat (EtherCAT) bitstream'i olsun:"
echo "        (litexcnc/Etherbone bitstream'i EtherCAT slave GORUNMEZ)"
echo "   3) Slave tara:"
echo "        ethercat slaves"
echo ""
echo "  NOT: EtherCAT master $IFACE arayuzunu ele gecirdi."
echo "       litexcnc/Etherbone'a donmek icin:"
echo "         sudo systemctl stop ethercat"
echo "         sudo ip addr add 192.168.1.3/24 dev $IFACE"
line
exit 0

