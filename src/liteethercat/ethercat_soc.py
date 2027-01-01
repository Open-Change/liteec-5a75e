#!/usr/bin/env python3
"""
EtherCAT Slave SoC for Colorlight 5A-75E rev 8.2 (same pinout as 6.0).
"""

from migen import *
from litex.soc.cores.clock import *
from litex.soc.integration.soc_core import *
from litex.soc.integration.builder import *
from litex_boards.platforms import colorlight_5a_75e
#from liteeth.phy.ecp5rgmii import LiteEthPHYRGMII
#from liteeth.phy.parallel.rgmii.ecp5rgmii import LiteEthPHYRGMII
#from liteeth.phy.parallel.rgmii.ecp5 import LiteEthPHYRGMII
from liteeth.phy.ecp5rgmii import LiteEthPHYRGMII
from litex.build.io import DDROutput, DDRInput
from ethercat_top import EtherCATSlave
from ethercat_dl_router import EtherCATLoopbackRouter
from colorlight_phy_init import ColorlightAutoPHYConfig
from litescope import LiteScopeAnalyzer
from migen.genlib.cdc import MultiReg

import os

# ============================================================================
# PIN.JSON YUKLEYICI (2026-12-31)
# ----------------------------------------------------------------------------
# Pin yerlerini JSON dosyasindan okumak icin:
#   PIN_JSON=config/pin.json python3 ethercat_soc.py --build
# Varsayilan: ../config/pin.json (bu dosyanin yanindan bir ust dizin).
# Oncelik: ortam degiskeni (PWM_PINS=...) > pin.json > kod icindeki varsayilan.
# Pin yazimi: FPGA ball adi (C4, M9) VEYA konnektor pini (j1:0, j8:6).
#   Konnektor pini verilirse config/encoder_modules.json pin_inventory'den
#   ball adina cevrilir (j8:6 -> M9).
# ============================================================================
_PIN_JSON_DEFAULT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "config", "pin.json")
PIN_JSON = os.environ.get("PIN_JSON", _PIN_JSON_DEFAULT)


def _pin_ball_map():
    """config/encoder_modules.json pin_inventory -> {konnektor_pini: ball}."""
    import json
    inv_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "config",
        "encoder_modules.json")
    try:
        inv = json.load(open(inv_path))["pin_inventory"]
    except Exception:
        return {}
    return {e["pin"]: e["fpga"] for e in inv if ":" in e.get("pin", "")}


def _resolve_pin(p, ball_map):
    """'j8:6' -> 'M9' ; 'M9' -> 'M9' (ball adi aynen kalir)."""
    if not p:
        return p
    p = p.strip()
    if ":" in p:
        return ball_map.get(p, p)
    return p


def load_pin_json(path=None):
    """pin.json oku -> dict (pwm, pwm_dir, step, step_dir, enc, uart_tx, uart_rx).

    Dosya yoksa bos dict doner (kod icindeki varsayilanlar kullanilir).
    """
    import json
    path = path or PIN_JSON
    if not path or not os.path.isfile(path):
        return {}
    d = json.load(open(path))
    bm = _pin_ball_map()
    out = {}

    pwm = d.get("pwm") or []
    if pwm:
        out["pwm"] = [_resolve_pin(e.get("pwm"), bm) for e in pwm]
        out["pwm_dir"] = [_resolve_pin(e.get("dir"), bm) for e in pwm]

    sg = d.get("stepgen") or []
    if sg:
        out["step"] = [_resolve_pin(e.get("step"), bm) for e in sg]
        out["step_dir"] = [_resolve_pin(e.get("dir"), bm) for e in sg]

    enc = d.get("encoder") or []
    if enc:
        out["enc"] = [(_resolve_pin(e.get("a"), bm),
                       _resolve_pin(e.get("b"), bm),
                       _resolve_pin(e.get("z"), bm)) for e in enc]

    uart = d.get("uart") or {}
    st = uart.get("serial_term") or {}
    if st.get("tx"):
        out["uart_tx"] = _resolve_pin(st["tx"], bm)
    if st.get("rx"):
        out["uart_rx"] = _resolve_pin(st["rx"], bm)
    ub = uart.get("uartbone") or {}
    if ub.get("tx"):
        out["uartbone_tx"] = _resolve_pin(ub["tx"], bm)
    if ub.get("rx"):
        out["uartbone_rx"] = _resolve_pin(ub["rx"], bm)

    # 2026-12-31: GPIO (adlandirilmis IO pinleri)
    #   { "index": 4, "name": "spindle-cw", "pin": "j1:2", "dir": "out" }
    #   { "index": 0, "name": "alarm-x",    "pin": "j13:0", "dir": "in" }
    # index = gpio_out/gpio_in PDO indeksi (0..47) -> HAL liteec.gpio-out-NN
    gpio = d.get("gpio") or []
    if gpio:
        out["gpio_out"] = [(int(e["index"]), _resolve_pin(e.get("pin"), bm))
                           for e in gpio if e.get("dir", "out") == "out"]
        out["gpio_in"] = [(int(e["index"]), _resolve_pin(e.get("pin"), bm))
                          for e in gpio if e.get("dir") == "in"]
    return out


_PINCFG = load_pin_json()
if _PINCFG:
    print("PIN_JSON: %s (yuklendi)" % PIN_JSON)

# TESHIS BAYRAGI: RAW_LOOPBACK=1 ortam degiskeni ile ESC atlanip her iki
# PHY'de ham loopback yapilir. Varsayilan 0 (normal ESC yolu).
RAW_LOOPBACK = os.environ.get("RAW_LOOPBACK", "0") == "1"
# DIRECT_LOOPBACK=1: CDC FIFO'lari da atla, phy.source->phy.sink dogrudan.
DIRECT_LOOPBACK = os.environ.get("DIRECT_LOOPBACK", "0") == "1"
# ESC_BYPASS=1: ESC'yi atla ama mux/demux routing'i koru (izolasyon testi).
ESC_BYPASS = os.environ.get("ESC_BYPASS", "0") == "1"
# TX_NO_SF=1: TX store-and-forward KAPALI (duz CDC). Teshis icin.
TX_NO_SF = os.environ.get("TX_NO_SF", "0") == "1"
# NO_PHY_FORCE=1: custom 100M zorlamasini atla (standart PHY init, 1000M).
NO_PHY_FORCE = os.environ.get("NO_PHY_FORCE", "0") == "1"
# PHY_1000M=1: soft reset yap ama 100M zorlamayi atla -> PHY 1000M'e autoneg.
PHY_1000M = os.environ.get("PHY_1000M", "0") == "1"
# FIFO_DEPTH: CDC FIFO derinligi. 1000M icin 256 onerilir (125->25MHz oran).
FIFO_DEPTH = int(os.environ.get("FIFO_DEPTH", "64"))
# ANALYZER=1: LiteScope sinyal analizorunu dahil et. VARSAYILAN 0 (KAPALI).
# 2026-12-12: Analyzer (3 grup x depth 2048) BRAM/routing congestion yaratip
# eth_clocks0_rx (125MHz) timing'ini bozuyordu (124.78 FAIL). Kapatinca timing
# rahatlar. Sadece derin debug gerekince ANALYZER=1 ile ac.
ANALYZER = os.environ.get("ANALYZER", "0") == "1"
# FCS_NONE=1: FcsReplacer'i tamamen atla (referans proje gibi). IgH master testi icin.
FCS_NONE = os.environ.get("FCS_NONE", "0") == "1"
# DEBUG_PINS_ENABLE=0 (VARSAYILAN): HUB75 debug pinleri PASIF.
# soru.txt ON KOSUL: "eger debug pinleri var ise yazilim pasif yap
# (ileriki zamanlarda aktif olabilir)". 0 iken debug_j1..j16 HIC
# request edilmez ve HUB75 konnektorlerine debug sinyali surulmez.
# 1 yapilirsa eski debug davranisi (dbg_cmd/dbg_state/dbg_dg_len/...)
# aynen geri gelir.
DEBUG_PINS_ENABLE = os.environ.get("DEBUG_PINS_ENABLE", "0") == "1"
# 2026-12-23 EKLEME (kullanici talebi): T6 user LED (DATA_LED-, active low)
# watchdog OK iken 1 sn periyotla blink eder.
# ONEMLI: T6 pini platform taniminda HEM "user_led_n" HEM "serial" (UARTBone
# tx) olarak geciyor. UARTBone acikken T6'yi UART surer (idle=1 -> LED sonuk).
# Bu yuzden UARTBone VARSAYILAN KAPALI (UARTBONE_ENABLE=0) ve T6 LED'e ayrilir.
#
# 2026-12-24 DEGISIKLIK (kullanici talebi):
#   "SoC icinde UARTBone'u kosullu yapip T6'yi LED'e baglandi. IPTAL oldu.
#    out pinlerinden birine ata (ornek gpio 47) ilerde serial tx olarak
#    kullanilsin. out pinlerinden birine ata (ornek gpio 47) ilerde serial rx
#    olarak kullanilsin."
#   => UARTBone artik T6/R7'yi KULLANMIYOR. Ayri bir "serial_alt" kaynagi
#      tanimlandi: tx = gpio 47 (HUB75 J8:6 = M9), rx = gpio 90 (J16:0 = G14).
#      T6 her zaman user LED (UserLedBlink) olarak kalir; R7 (KEY) bosta
#      kalir (ileride reset/KEY olarak kullanilabilir).
#      UARTBone (LiteScope analyzer veri koprusu) gerekirse UARTBONE_ENABLE=1.
UARTBONE_ENABLE = os.environ.get("UARTBONE_ENABLE", "0") == "1"
# 2026-12-26 DUZELTME (kullanici): "her ikiside j8 olamaz. biri j16 tasi"
#   J8 = OUTPUT buffer (U25/U26/U27, FPGA -> konnektor) -> J8'deki pin GIRIS
#   olarak OKUNAMAZ. Bu yuzden RX, INPUT buffer'li J16'ya tasindi:
#     tx = gpio 47 -> HUB75 J8:6 = M9   (OUTPUT buffer, FPGA -> konnektor) OK
#     rx = gpio 90 -> HUB75 J16:0 = G14 (INPUT buffer, konnektor -> FPGA) OK
#   (litex-boards colorlight_5a_75e _io_v6_0: j8 = "P7 M7 P8 - R8 M8 M9",
#    j16 = "G14 G13 F12 - F13 F14 E14"; 4. pozisyon "-" = GND.
#    Bu pinler DEBUG_PINS_ENABLE=0 iken tamamen bostadir.)
#   gpio numarasi: debug_jN = (N-1)*6 .. (N-1)*6+5 -> j8:6=47, j16:0=90.
UART_TX_PIN = os.environ.get("UART_TX_PIN", _PINCFG.get("uart_tx", "M9"))   # gpio 47 (J8:6, OUTPUT)
UART_RX_PIN = os.environ.get("UART_RX_PIN", _PINCFG.get("uart_rx", "G14"))  # gpio 90 (J16:0, INPUT)

# 2026-12-26 EKLEME (kullanici: "8n1 9600 baud serial haberlesme ile linuxcnc
# yeni comp file ile terminal gibi calistirmak olabilir mi?"):
#   DUZ UART (UARTBone DEGIL!) - terminal testi icin.
#   UARTBone = Stream2Wishbone (Wishbone koprusu, binary cerceve) -> terminal
#   olarak KULLANILAMAZ. Bu yuzden AYRI bir duz UART eklendi:
#     SERIAL_TERM_ENABLE=1 -> M9 (tx, J8:6 OUTPUT) / G14 (rx, J16:0 INPUT)
#     uzerinde 9600 8N1 duz UART; RX -> TX ECHO (+ '?' -> 'O' yanit).
#   NOT: UARTBONE_ENABLE=1 ile AYNI ANDA kullanilamaz (ayni pinler M9/G14).
SERIAL_TERM_ENABLE = os.environ.get("SERIAL_TERM_ENABLE", "0") == "1"
SERIAL_TERM_BAUD = int(os.environ.get("SERIAL_TERM_BAUD", "9600"))

# 2026-12-24 EKLEME (kullanici: "sanal ve real encoder A B Z okuma pinleri
# olacak"): GERCEK ENCODER A/B/Z pinleri (4 eksen x 3 pin = 12 pin).
#
# KART: Colorlight 5A-75E **V8.2** (kullanici 2026-12-24 dogruladi).
#   Kaynak: cleverfox/chubby75 5a-75e/hardware_V8.2.md
#   V8.2 pinout'u litex-boards'in "6.0" tablosuyla BIREBIR AYNI
#   (J10/J11/J12/J13..J16 satir satir dogrulandi) -> revision="6.0" DOGRU.
#
# KULLANICI DONANIM DEGISIKLIGI (2026-12-24):
#   outpin U23,U24,U28 -> J1,J2,J3,J4 RGB pinleri  (CIKIS)
#   outpin U25,U26,U27 -> J5,J6,J7,J8 RGB pinleri  (CIKIS)
#   inputpin U14,U16,U18 -> J9,J10,J11,J12 RGB pinleri  (GIRIS)
#   inputpin U9,U12,U15  -> J13,J14,J15,J16 RGB pinleri (GIRIS)
#   => J9..J16 RGB pinleri ARTIK FPGA'ya GIRIS (74HC245/74LVC245 yonu
#      konnektor -> FPGA). Encoder A/B/Z bu yuzden J9..J16'dan secilir.
#   => J1..J8 CIKIS: ileride step/dir/pwm/gpio_out icin kullanilmali.
#
# ATAMA (her eksen KENDI konnektorunde, HUB75 pin 1/2/3 = R0/G0/B0):
#   enc-00 -> J9  : A=P11 (pin1 R0), B=N11 (pin2 G0), Z=M11 (pin3 B0)
#   enc-01 -> J10 : A=R14 (pin1 R0), B=T14 (pin2 G0), Z=D16 (pin3 B0)
#   enc-02 -> J11 : A=B15 (pin1 R0), B=C14 (pin2 G0), Z=T15 (pin3 B0)
#   enc-03 -> J12 : A=P13 (pin1 R0), B=N12 (pin2 G0), Z=N13 (pin3 B0)
#   (J9=U16, J10=U18/U16, J11=U16/U14, J12=U14 -> hepsi INPUT buffer)
#   Bu pinlerin hicbiri eth0/eth1/clk25/led ile CAKISMAZ (v6.0 tablosu).
#   NOT: FoXCNC JSON'daki konnektor pozisyonlari v7.1 pinout'una aitti;
#        v6.0'da j9:4=K15 ve j9:6=L16 eth1 pinleri oldugu icin o atama
#        nextpnr'de "cannot be bound to bel ... eth1_tx_data[3]" hatasi
#        verdi (2026-12-24 BUILD 1). Bu yuzden v6.0 tablosu kullanildi.
# Env ile degistirilebilir: ENC_PINS="A,B,Z;A,B,Z;A,B,Z;A,B,Z"
_enc_pins_env = os.environ.get("ENC_PINS", "")
if _enc_pins_env:
    ENC_PINS = [tuple(p.split(",")) for p in _enc_pins_env.split(";")]
elif _PINCFG.get("enc"):
    ENC_PINS = _PINCFG["enc"]
else:
    ENC_PINS = [
        ("P11", "N11", "M11"),   # enc-00: J9  pin1/2/3 (R0/G0/B0)
        ("R14", "T14", "D16"),   # enc-01: J10 pin1/2/3 (R0/G0/B0)
        ("B15", "C14", "T15"),   # enc-02: J11 pin1/2/3 (R0/G0/B0)
        ("P13", "N12", "N13"),   # enc-03: J12 pin1/2/3 (R0/G0/B0)
    ]
# 2026-12-24 EKLEME (M4 - PWM URETECI): 5 KANAL PWM CIKIS PINLERI
# KULLANICI DONANIM DEGISIKLIGI: J1..J8 = OUTPUT buffer (U23/U24/U28 ->
# J1..J4, U25/U26/U27 -> J5..J8). PWM cikislari bu konnektorlerden secilir
# (HUB75 pin 1/2/3 = R0/G0/B0).
#
# 2026-12-24 DUZELTME (kullanici: "liteec.spindle-0-dir ve
# liteec.spindle-0-pwm olmasi gerekir" + litexcnc pwm.html):
#   litexcnc PWM "pwmdirection" tipi IKI pin ister: pwm + direction.
# 2026-12-24 DUZELTME 2 (kullanici: "pwm-00..04 hepsi pwmdirection olmali"):
#   => 5 KANALIN TAMAMI pwmdirection: her kanal icin pwm + direction
#   => her kanal KENDI konnektorunde: pwm = pin1 (R0), dir = pin2 (G0)
# ATAMA (varsayilan):
#   pwm-00 (spindle) : pwm = J1:1 = C4 , dir = J1:2 = D4
#   pwm-01           : pwm = J2:1 = F3 , dir = J2:2 = F5
#   pwm-02           : pwm = J3:1 = G5 , dir = J3:2 = H5
#   pwm-03           : pwm = J4:1 = C1 , dir = J4:2 = D1
#   pwm-04           : pwm = J5:1 = G2 , dir = J5:2 = G1
# NOT: J8:6 (M9) UARTBone tx + J16:0 (G14) UARTBone rx icin ayrilmistir ->
#      PWM pinleri oradan SECILMEZ. J6:5 = T2 (PHY mdio) -> kullanilmaz.
#      Bu pinler DEBUG_PINS_ENABLE=0 iken tamamen bostur.
# Env ile degistirilebilir:
#   PWM_PINS="C4,F3,G5,C1,G2"  PWM_DIR_PINS="D4,F5,H5,D1,G1"
PWM_PINS = os.environ.get(
    "PWM_PINS", ",".join(_PINCFG.get("pwm", ["C4", "F3", "G5", "C1", "G2"]))
).split(",")
# PWM yon pinleri (pwmdirection tipi) - PWM_PINS ile AYNI sirada.
# Bos birakilirsa (PWM_DIR_PINS="") hicbir yon pini surulmez.
_pwm_dir_env = os.environ.get(
    "PWM_DIR_PINS", ",".join(_PINCFG.get("pwm_dir", ["D4", "F5", "H5", "D1", "G1"])))
PWM_DIR_PINS = [p for p in _pwm_dir_env.split(",") if p]

# 2026-12-25 EKLEME (kullanici: "f10 x100 gibi bir komut ile xpulse ve dirx
# sinyalleri, fiziksel olarak osilaskopa bakalim"):
# 4 EKSEN STEP/DIR CIKIS PINLERI (J6/J7 - OUTPUT buffer, BOSTA).
# PDI'deki stepgen[i].step_pulse / stepgen[i].step_dir sinyalleri pad'e
# surulur (StepGenAxis: STEPLEN=5us puls, dir 1=+ / 0=-).
# ATAMA (varsayilan; her eksen icin step + dir):
#   axis-00 (X): step = J6:2 = L5 , dir = J6:3 = P2
#   axis-01 (Y): step = J6:5 = R2 , dir = J6:7 = R3
#   axis-02 (Z): step = J7:2 = R4 , dir = J7:3 = M5
#   axis-03 (A): step = J7:6 = N6 , dir = J7:7 = N7
# NOT: J6:6 = T2 (v7.1 mdio) ve J7:5 = P5 (v7.1 rst_n) KULLANILMADI;
#      J8:6 (M9) UARTBone tx + J16:0 (G14) UARTBone rx icin ayrilmistir.
# Env ile degistirilebilir:
#   STEP_PINS="L5,R2,R4,N6"  STEP_DIR_PINS="P2,R3,M5,N7"
STEP_PINS = [p for p in os.environ.get(
    "STEP_PINS", ",".join(_PINCFG.get("step", ["L5", "R2", "R4", "N6"]))).split(",") if p]
STEP_DIR_PINS = [p for p in os.environ.get(
    "STEP_DIR_PINS", ",".join(_PINCFG.get("step_dir", ["P2", "R3", "M5", "N7"]))).split(",") if p]

# LED blink periyodu (ms) ve watchdog zaman asimi (ms).
LED_BLINK_PERIOD_MS = int(os.environ.get("LED_BLINK_PERIOD_MS", "1000"))
LED_WD_TIMEOUT_MS   = int(os.environ.get("LED_WD_TIMEOUT_MS", "100"))
# 2026-12-23 EKLEME (kullanici talebi): FPGA stepgen zamanlama parametreleri
# (ns). Varsayilanlar ethercat.ini [JOINT_x] degerleriyle ayni:
#   DIRSETUP=10000, DIRHOLD=10000, STEPLEN=5000, STEPSPACE=5000
# (HAL parametreleri liteec.axis-0N-dirsetup/... ayni degerleri tasir;
#  ileride PDO/CSR ile runtime ayarlanabilir hale getirilebilir.)
STEPGEN_DIRSETUP_NS  = int(os.environ.get("STEPGEN_DIRSETUP_NS", "10000"))
STEPGEN_DIRHOLD_NS   = int(os.environ.get("STEPGEN_DIRHOLD_NS", "10000"))
STEPGEN_STEPLEN_NS   = int(os.environ.get("STEPGEN_STEPLEN_NS", "5000"))
STEPGEN_STEPSPACE_NS = int(os.environ.get("STEPGEN_STEPSPACE_NS", "5000"))


class UserLedBlink(Module):
    """T6 user LED (active low): watchdog OK iken 1 sn periyotla blink.

    Watchdog OK = master son wd_timeout_ms icinde SM3 (TxPDO) okudu.
    Master okumayi keserse (link kopmasi / master olumu / LinuxCNC kapanmasi)
    LED sonuk kalir. Boylece LED gercek bir "master canli" gostergesidir.

    master_read : giris, master'in SM3 okuma strobu (ecat_read_active).
    led_n       : cikis, T6 (active low; 0 = LED yanik).
    """
    def __init__(self, sys_clk_freq, wd_timeout_ms=100, blink_period_ms=1000):
        self.master_read = Signal()
        self.led_n       = Signal(reset=1)

        wd_cycles   = int(sys_clk_freq * wd_timeout_ms / 1000)
        half_cycles = int(sys_clk_freq * blink_period_ms / 2000)
        if wd_cycles < 2:
            wd_cycles = 2
        if half_cycles < 2:
            half_cycles = 2

        rd_d        = Signal()
        # reset=wd_cycles -> baslangicta watchdog ZAMAN ASIMI (LED sonuk).
        wd_cnt      = Signal(max=wd_cycles + 1, reset=wd_cycles)
        wd_ok       = Signal()
        blink_cnt   = Signal(max=half_cycles + 1)
        blink_state = Signal()

        self.sync += [
            rd_d.eq(self.master_read),
            # Watchdog sayaci: master okuma kenarinda sifirlanir.
            If(self.master_read & ~rd_d,
                wd_cnt.eq(0),
            ).Elif(wd_cnt != wd_cycles,
                wd_cnt.eq(wd_cnt + 1),
            ),
            wd_ok.eq(wd_cnt != wd_cycles),
            # Blink: yarim periyotta bir toggle -> tam periyot = blink_period_ms
            If(blink_cnt == (half_cycles - 1),
                blink_cnt.eq(0),
                blink_state.eq(~blink_state),
            ).Else(
                blink_cnt.eq(blink_cnt + 1),
            ),
        ]
        # active low: LED yanik = 0
        self.comb += self.led_n.eq(~(wd_ok & blink_state))

class CRG(Module):
    def __init__(self, platform, clk_in):
        self.clock_domains.cd_sys = ClockDomain()
        self.submodules.pll = pll = ECP5PLL()
        pll.register_clkin(clk_in, 25e6)
        # NOT: 50 MHz'de kritik yol (phy_init -> CDC FIFO -> PU cmd_match ->
        # FMMU activate) ~36 ns olup setup ihlali veriyordu (max 27 MHz).
        # 2026-12-09: PacketCDC eklendikten sonra sys max 25.19 MHz'e dustu;
        # 25 MHz'de marj cok dardi. 20 MHz'e indirildi (50 ns periyot, %25 marj).
        pll.create_clkout(self.cd_sys, 20e6)


class EtherCATSoC(SoCMini):
    def __init__(self, platform, **kwargs):
        sys_clk_freq = int(20e6)

        # --- CPU yok: saf ESC + debug koprusu ---
        #kwargs["cpu_type"]             = None
        #kwargs["integrated_rom_size"]  = 0
        #kwargs["integrated_sram_size"] = 0
        #kwargs["with_uart"]            = False   # UART yerine UARTBone kullaniyoruz
        #kwargs["with_timer"]           = False

        #SoCCore.__init__(self, platform, sys_clk_freq, ident="EtherCAT ESC SoC", **kwargs)
        SoCMini.__init__(self, platform, sys_clk_freq, ident="EtherCAT ESC SoC", **kwargs)
        clk25 = platform.request("clk25")
        self.submodules.crg = CRG(platform, clk25)

        # Debug koprusu: host'tan CSR erisimi
        # 2026-12-23: UARTBone VARSAYILAN KAPALI (UARTBONE_ENABLE=0) -> T6 pini
        # user LED'e ayrilir (bkz. UserLedBlink).
        # 2026-12-24 DEGISIKLIK: UARTBone artik T6/R7'yi KULLANMIYOR; ayri
        # "serial_alt" kaynagi (tx=gpio 47 / M9, rx=gpio 90 / G14) kullanilir.
        # Boylece T6 LED olarak kalir, R7 (KEY) bosta kalir.
        # (Eski kod: add_uartbone(name="serial") -> T6=tx, R7=rx; KALDIRILDI.)
        if UARTBONE_ENABLE:
            from litex.build.generic_platform import Pins, Subsignal, IOStandard
            platform.add_extension([
                ("serial_alt", 0,
                    Subsignal("tx", Pins(UART_TX_PIN)),   # gpio 47 (J8:6, OUTPUT)
                    Subsignal("rx", Pins(UART_RX_PIN)),   # gpio 90 (J16:0, INPUT)
                    IOStandard("LVCMOS33")
                ),
            ])
            # NOT: add_uartbone(name=..., uart_name=...) -> pads kaynagi
            # "uart_name" ile secilir (LiteX soc.py:1608). name = CSR adi.
            self.add_uartbone(name="uartbone", uart_name="serial_alt",
                              baudrate=921600)
        # ===================================================================
        # 2026-12-26: DUZ UART (terminal) - SERIAL_TERM_ENABLE=1
        # ===================================================================
        # UARTBone (Stream2Wishbone) binary protokol oldugu icin terminal
        # olarak KULLANILAMAZ. Bu blok AYRI bir duz UART ekler:
        #   M9 (tx, J8:6 OUTPUT) / G14 (rx, J16:0 INPUT), 9600 8N1
        #   RX byte -> TX byte ECHO ; '?' (0x3F) -> 'O' (0x4F) yanit
        # UARTBONE_ENABLE=1 ile AYNI ANDA kullanilamaz (ayni pinler).
        if SERIAL_TERM_ENABLE and UARTBONE_ENABLE:
            raise ValueError(
                "UARTBONE_ENABLE=1 ve SERIAL_TERM_ENABLE=1 birlikte "
                "kullanilamaz (ayni pinler: M9/G14)")
        if SERIAL_TERM_ENABLE:
            from litex.build.generic_platform import Pins, Subsignal, IOStandard
            from litex.soc.cores.uart import RS232PHY
            platform.add_extension([
                ("serial_term", 0,
                    Subsignal("tx", Pins(UART_TX_PIN)),   # gpio 47 (J8:6, OUTPUT)
                    Subsignal("rx", Pins(UART_RX_PIN)),   # gpio 90 (J16:0, INPUT)
                    IOStandard("LVCMOS33")
                ),
            ])
            pads = platform.request("serial_term", 0)
            self.submodules.serial_term_phy = RS232PHY(
                pads, sys_clk_freq, baudrate=SERIAL_TERM_BAUD)
            # ECHO: RX -> TX ; '?' (0x3F) -> 'O' (0x4F) yanit
            self.comb += [
                self.serial_term_phy.sink.valid.eq(
                    self.serial_term_phy.source.valid),
                self.serial_term_phy.sink.data.eq(Mux(
                    self.serial_term_phy.source.data == 0x3F, 0x4F,
                    self.serial_term_phy.source.data)),
                self.serial_term_phy.source.ready.eq(
                    self.serial_term_phy.sink.ready),
            ]
        #self.add_csr_bridge()
        # ===================================================================
        # MDIO: paylasilan bus (GERCEK pinler: mdio=T4, mdc=R5, rst_n=R6)
        # ===================================================================
        # 2026-12-12 DUZELTME (web dogrulama): litex-boards colorlight_5a_75e
        # _io_v8_2 (v6.0 ile ayni pinout) ve q3k/chubby75 hardware_V6.0.md:
        #   MDIO=T4, MDC=R5, PHYRST#=R6 (iki PHY arasinda ORTAK).
        # ONCEKI "T2/P3/P5" yorumu YANLIS/eskiydi (T2=HUB75 J6 pini, P3=HUB75).
        # Dogru pinler T4/R5/R6'dir; asagidaki kod bunlari kullanir.
        from litex.build.generic_platform import Pins, Subsignal, IOStandard

        platform.add_extension([
            ("eth_mdio_shared", 0,
                # 2026-12-09 DUZELTME: v6.0 GERCEK pinleri (hardware_V6.0.md):
                #   MDIO=T4, MDC=R5, PHYRST#=R6
                # Onceki kod YANLIS v7.1 pinlerini (T2/P3) kullaniyordu.
                Subsignal("mdio", Pins("T4")),
                Subsignal("mdc",  Pins("R5")),
                IOStandard("LVCMOS33")
            ),
        ])

        mdio_pads = platform.request("eth_mdio_shared")
        # force_100m=False (PHY_1000M=1): 10/100/1000 reklam -> 1000M autoneg.
        # 100M RGMII RX yolu bozuk oldugu icin 1000M sart (FoXCNC kanitli).
        self.submodules.phy_init = ColorlightAutoPHYConfig(
            mdio_pads, force_100m=not PHY_1000M)
        #LiteEthPHYRGMII.tx_clk_freq = 25e6
        #LiteEthPHYRGMII.rx_clk_freq = 25e6

        # ------------------------------------------------------------------
        # DEBUG PINLERI (soru.txt ON KOSUL): DEBUG_PINS_ENABLE=0 iken PASIF.
        # HUB75 konnektorleri (j1..j16) debug sinyali surmez; pinler serbest
        # kalir (ileride GPIO/PWM/StepGen/Encoder olarak kullanilabilir).
        # ------------------------------------------------------------------
        if DEBUG_PINS_ENABLE:
            add_debug_hub75_resources(platform)

            debug_j1 = platform.request("debug_j1", 0)
            debug_j2 = platform.request("debug_j2", 0)
            debug_j3 = platform.request("debug_j3", 0)
            debug_j4 = platform.request("debug_j4", 0)
            debug_j5 = platform.request("debug_j5", 0)
            # debug_j6 KALDIRILDI: j6 pozisyon 5 = T2 (PHY mdio) ile cakisiyor.
            debug_j7 = platform.request("debug_j7", 0)
            debug_j8 = platform.request("debug_j8", 0)
            # Colorlight 5A-75E'de toplam 16 HUB75 konnektor vardir (j1..j16).
            # j9..j16 ek debug kanallari (WKC, adres, uzunluk, link durumu).
            debug_j9  = platform.request("debug_j9", 0)
            debug_j10 = platform.request("debug_j10", 0)
            debug_j11 = platform.request("debug_j11", 0)
            debug_j12 = platform.request("debug_j12", 0)
            debug_j13 = platform.request("debug_j13", 0)
            debug_j14 = platform.request("debug_j14", 0)
            debug_j15 = platform.request("debug_j15", 0)
            debug_j16 = platform.request("debug_j16", 0)

        # ===================================================================
        # Iki PHY: dahili MDIO baslatmayi devre disi birak
        # ===================================================================
        self.submodules.ethphy0 = LiteEthPHYRGMII(
            clock_pads=platform.request("eth_clocks", 0),
            pads=platform.request("eth", 0),
            # FoXCNC (calisan) bitstream ile ayni RGMII delay'ler:
            #   TX clock delay = 0 (RTL8211F dahili TX delay kullaniyor)
            #   RX delay = 2ns (80 tap)
            # ONCEKI 1.5ns/1.5ns TX clock'u 1.5ns kaydirip PHY'nin TX veriyi
            # yanlis orneklemesine yol aciyordu -> bozuk frame -> Rx=0.
            tx_delay=0,
            rx_delay=2e-9,
            with_hw_init_reset=False,  # custom phy_init PHY'yi yonetir
            with_inband_status=True,
        )

        self.submodules.ethphy1 = LiteEthPHYRGMII(
            clock_pads=platform.request("eth_clocks", 1),
            pads=platform.request("eth", 1),
            tx_delay=0,
            rx_delay=2e-9,
            with_hw_init_reset=False,
            with_inband_status=True,
        )

        # NO_PHY_FORCE/PHY_1000M: PHY 1000M'e link olur -> eth_rx = 125MHz (8ns).
        # Aksi halde 100M -> 25MHz (40ns).
        _eth_rx_period = 8.0 if (NO_PHY_FORCE or PHY_1000M) else 40.0
        self.platform.add_period_constraint(
            self.ethphy0.crg.cd_eth_rx.clk, _eth_rx_period
        )
        self.platform.add_period_constraint(
            self.ethphy1.crg.cd_eth_rx.clk, _eth_rx_period
        )
        self.platform.add_period_constraint(
            self.crg.cd_sys.clk, 50.0
        )
        self.platform.add_false_path_constraints(
            self.crg.cd_sys.clk,
            self.ethphy0.crg.cd_eth_rx.clk,
            self.ethphy0.crg.cd_eth_tx.clk,
            self.ethphy1.crg.cd_eth_rx.clk,
            self.ethphy1.crg.cd_eth_tx.clk,
        )

        self.platform.add_false_path_constraints(
            self.ethphy0.crg.cd_eth_rx.clk,
            self.ethphy1.crg.cd_eth_rx.clk,
            self.ethphy1.crg.cd_eth_tx.clk,
        )

        self.platform.add_false_path_constraints(
            self.ethphy0.crg.cd_eth_tx.clk,
            self.ethphy1.crg.cd_eth_rx.clk,
            self.ethphy1.crg.cd_eth_tx.clk,
        )


        # ===================================================================
        # ESC + Router
        # ===================================================================
        self.submodules.esc_core = EtherCATSlave(
            stepgen_dirsetup_ns=STEPGEN_DIRSETUP_NS,
            stepgen_dirhold_ns=STEPGEN_DIRHOLD_NS,
            stepgen_steplen_ns=STEPGEN_STEPLEN_NS,
            stepgen_stepspace_ns=STEPGEN_STEPSPACE_NS)

        # ===================================================================
        # 2026-12-23 EKLEME (kullanici talebi): T6 user LED (DATA_LED-)
        # Watchdog OK iken 1 sn periyotla blink eder.
        #   Watchdog OK = master son LED_WD_TIMEOUT_MS icinde SM3 (TxPDO)
        #   okudu (SM3 kanalinin ecat_read_active strobu). Master okumayi
        #   keserse (link kopmasi / master olumu / LinuxCNC kapanmasi) LED
        #   sonuk kalir -> gercek "master canli" gostergesi.
        # 2026-12-24: UARTBone artik T6'yi kullanmiyor (serial_alt: gpio 47/90)
        # -> T6 LED KOSULSUZ olarak baglanir (UARTBONE_ENABLE=1 iken de).
        # ===================================================================
        user_led_n = platform.request("user_led_n", 0)
        self.submodules.led_blink = led_blink = UserLedBlink(
            sys_clk_freq,
            wd_timeout_ms=LED_WD_TIMEOUT_MS,
            blink_period_ms=LED_BLINK_PERIOD_MS,
        )
        self.comb += [
            # SM3 (TxPDO) kanali: master okuma strobu
            led_blink.master_read.eq(
                self.esc_core.mem.sm.channels[3].ecat_read_active
            ),
            user_led_n.eq(led_blink.led_n),
        ]

        # ===================================================================
        # 2026-12-24 EKLEME (kullanici: "sanal ve real encoder A B Z okuma
        # pinleri olacak"): GERCEK ENCODER A/B/Z PINLERI
        # -------------------------------------------------------------------
        # KART: Colorlight 5A-75E V8.2 (kullanici dogruladi). V8.2 pinout'u
        # litex-boards "6.0" tablosuyla ayni -> revision="6.0".
        # KULLANICI DONANIM DEGISIKLIGI: J9..J16 RGB pinleri INPUT buffer
        # (U14/U16/U18 -> J9..J12, U9/U12/U15 -> J13..J16); J1..J8 OUTPUT
        # (U23/U24/U28 -> J1..J4, U25/U26/U27 -> J5..J8).
        # ATAMA (her eksen kendi konnektorunde, HUB75 pin 1/2/3 = R0/G0/B0):
        #   enc-00 -> J9  : A=P11  B=N11  Z=M11
        #   enc-01 -> J10 : A=R14  B=T14  Z=D16
        #   enc-02 -> J11 : A=B15  B=C14  Z=T15
        #   enc-03 -> J12 : A=P13  B=N12  Z=N13
        # NOT: Bu pinler HUB75 konnektorlerindedir ve DEBUG_PINS_ENABLE=0
        #      iken BOSTUR (debug_j* request edilmiyor). gpio_in PDO alani
        #      gpio_out echo'sudur (gercek okuma yok) -> cakisma yok.
        # Env ile degistirilebilir: ENC_PINS="A,B,Z;A,B,Z;A,B,Z;A,B,Z"
        # ===================================================================
        enc_pins = ENC_PINS
        enc_io = []
        for i, (pa, pb, pz) in enumerate(enc_pins):
            enc_io.append((
                "enc_io%d" % i, 0,
                Subsignal("a", Pins(pa)),
                Subsignal("b", Pins(pb)),
                Subsignal("z", Pins(pz)),
                IOStandard("LVCMOS33"),
            ))
        platform.add_extension(enc_io)
        for i in range(4):
            pads = platform.request("enc_io%d" % i, 0)
            self.comb += [
                self.esc_core.pdi.enc_a[i].eq(pads.a),
                self.esc_core.pdi.enc_b[i].eq(pads.b),
                self.esc_core.pdi.enc_z[i].eq(pads.z),
            ]

        # ===================================================================
        # 2026-12-24 EKLEME (M4 - PWM URETECI): 5 KANAL PWM CIKIS PINLERI
        # -------------------------------------------------------------------
        # PDI'deki pwm_out[0..4] (1 kHz, duty 0..10000) J1..J5 (OUTPUT buffer)
        # pinlerine surulur. Varsayilan: C4 (J1:1), F3 (J2:1), G5 (J3:1),
        # C1 (J4:1), G2 (J5:1).
        # 2026-12-24 DUZELTME 2: 5 KANALIN TAMAMI pwmdirection ->
        # PWM_DIR_PINS (varsayilan D4, F5, H5, D1, G1) yon cikislari surulur.
        # Env: PWM_PINS="C4,F3,G5,C1,G2"  PWM_DIR_PINS="D4,F5,H5,D1,G1"
        # ===================================================================
        pwm_io = []
        for i, p in enumerate(PWM_PINS):
            pwm_io.append((
                "pwm_out%d" % i, 0,
                Pins(p),
                IOStandard("LVCMOS33"),
            ))
        for i, p in enumerate(PWM_DIR_PINS):
            pwm_io.append((
                "pwm_dir%d" % i, 0,
                Pins(p),
                IOStandard("LVCMOS33"),
            ))
        platform.add_extension(pwm_io)
        for i in range(len(PWM_PINS)):
            pads = platform.request("pwm_out%d" % i, 0)
            self.comb += pads.eq(self.esc_core.pdi.pwm_out[i])
        for i in range(len(PWM_DIR_PINS)):
            pads = platform.request("pwm_dir%d" % i, 0)
            self.comb += pads.eq(self.esc_core.pdi.pwm_dir[i])

        # ===================================================================
        # 2026-12-25 EKLEME: 4 EKSEN STEP/DIR CIKIS PINLERI (osilaskop testi)
        # -------------------------------------------------------------------
        # PDI'deki stepgen[i].step_pulse / step_dir sinyalleri J6/J7
        # (OUTPUT buffer) pinlerine surulur. Varsayilan:
        #   axis-00 (X): step = L5 (J6:2) , dir = P2 (J6:3)
        #   axis-01 (Y): step = R2 (J6:5) , dir = R3 (J6:7)
        #   axis-02 (Z): step = R4 (J7:2) , dir = M5 (J7:3)
        #   axis-03 (A): step = N6 (J7:6) , dir = N7 (J7:7)
        # Env: STEP_PINS="L5,R2,R4,N6"  STEP_DIR_PINS="P2,R3,M5,N7"
        # ===================================================================
        step_io = []
        for i, p in enumerate(STEP_PINS):
            step_io.append((
                "step_out%d" % i, 0,
                Pins(p),
                IOStandard("LVCMOS33"),
            ))
        for i, p in enumerate(STEP_DIR_PINS):
            step_io.append((
                "step_dir%d" % i, 0,
                Pins(p),
                IOStandard("LVCMOS33"),
            ))
        platform.add_extension(step_io)
        for i in range(len(STEP_PINS)):
            pads = platform.request("step_out%d" % i, 0)
            self.comb += pads.eq(self.esc_core.pdi.stepgen[i].step_pulse)
        for i in range(len(STEP_DIR_PINS)):
            pads = platform.request("step_dir%d" % i, 0)
            self.comb += pads.eq(self.esc_core.pdi.stepgen[i].step_dir)

        # ===================================================================
        # 2026-12-31 EKLEME: GPIO (ADLANDIRILMIS IO PINLERI) - pin.json "gpio"
        # -------------------------------------------------------------------
        # pin.json "gpio" bolumu:
        #   { "index": 4, "name": "spindle-cw", "pin": "j1:2",  "dir": "out" }
        #   { "index": 0, "name": "alarm-x",    "pin": "j13:0", "dir": "in"  }
        # index = gpio_out/gpio_in PDO indeksi (0..47)
        #   -> HAL: liteec.gpio-out-NN / liteec.gpio-in-NN
        # out: pdi.gpio_out_safe[idx] -> pad (wd_ok=0 -> 0, failsafe)
        # in : pad -> pdi.gpio_in[idx] + gpio_in_real_mask[idx]=1
        #      (mask=0 olan indeksler ESKI DAVRANIS: gpio_out echo)
        # ===================================================================
        gpio_out_cfg = _PINCFG.get("gpio_out", [])
        gpio_in_cfg = _PINCFG.get("gpio_in", [])
        if gpio_out_cfg or gpio_in_cfg:
            gpio_io = []
            for idx, p in gpio_out_cfg:
                gpio_io.append(("gpio_out%d" % idx, 0, Pins(p),
                                IOStandard("LVCMOS33")))
            for idx, p in gpio_in_cfg:
                gpio_io.append(("gpio_in%d" % idx, 0, Pins(p),
                                IOStandard("LVCMOS33")))
            platform.add_extension(gpio_io)
            for idx, p in gpio_out_cfg:
                pads = platform.request("gpio_out%d" % idx, 0)
                self.comb += pads.eq(self.esc_core.pdi.gpio_out_safe[idx])
            for idx, p in gpio_in_cfg:
                pads = platform.request("gpio_in%d" % idx, 0)
                self.comb += self.esc_core.pdi.gpio_in[idx].eq(pads)
                self.comb += self.esc_core.pdi.gpio_in_real_mask[idx].eq(1)

        # TESHIS: RAW_LOOPBACK=True iken ESC atlanir, her PHY kendi uzerinde
        # ham loopback yapar (RGMII RX/TX + kablo PHY tespiti icin).
        self.submodules.router = EtherCATLoopbackRouter(
            self.ethphy0,
            self.ethphy1,
            self.esc_core,
            raw_loopback=RAW_LOOPBACK,
            direct_loopback=DIRECT_LOOPBACK,
            fifo_depth=FIFO_DEPTH,
            esc_bypass=ESC_BYPASS,
            tx_no_sf=TX_NO_SF,
            fcs_none=FCS_NONE,
        )

        # ===================================================================
        # 2026-12-17 TESHIS: FcsReplacer debug degerlerini ESC register'a bagla
        # (BRD 0x0F00-0x0F0B ile okunur; PASS_THROUGH=1 iken de calisir)
        # ===================================================================
        if hasattr(self.router, "fcs"):
            self.comb += [
                self.esc_core.mem.regs.dbg_crc.eq(self.router.fcs.dbg_crc),
                self.esc_core.mem.regs.dbg_fcs.eq(self.router.fcs.dbg_fcs),
                self.esc_core.mem.regs.dbg_frames.eq(self.router.fcs.dbg_frames),
                self.esc_core.mem.regs.dbg_bytes.eq(self.router.fcs.dbg_bytes),
                self.esc_core.mem.regs.dbg_in.eq(self.router.fcs.dbg_in),
                self.esc_core.mem.regs.dbg_out.eq(self.router.fcs.dbg_out),
            ]
        self.comb += [
            self.esc_core.mem.regs.dbg_esc_in.eq(self.esc_core.pu.dbg_in_bytes),
            self.esc_core.mem.regs.dbg_esc_out.eq(self.esc_core.pu.dbg_out_bytes),
        ]
        for _i in range(16):
            self.comb += self.esc_core.mem.regs.dbg_cap[_i].eq(self.esc_core.pu.dbg_cap[_i])

        # ===================================================================
        # LiteScope: EtherCAT debug icin dahili sinyal analizoru
        # ===================================================================
        analyzer_signals = {
            # Grup 0: PU veri yolu (eskisi gibi)
            0: [
                self.esc_core.pu.sink.valid,
                self.esc_core.pu.sink.ready,
                self.esc_core.pu.sink.data,
                self.esc_core.pu.sink.last,
                self.esc_core.pu.source.valid,
                self.esc_core.pu.source.ready,
                self.esc_core.pu.source.data,
                self.esc_core.pu.source.last,
                self.esc_core.pu.wkc,
                self.esc_core.pu.dbg_cmd_match,
                self.esc_core.pu.dbg_state,
                self.esc_core.pu.dg_addr_reg,
                self.esc_core.pu.mem_logical_access_ok,
                self.esc_core.pu.mem_logical_would_hit,
                self.esc_core.mem.address_read,
                self.esc_core.mem.data_read,
                self.esc_core.mem.write_en,
                self.esc_core.mem.sii.address_read,     # PU'nun okudugu adres
                self.esc_core.mem.sii.data_read,        # SII'nin dondurdugu veri
                self.esc_core.mem.sii.hit,              # SII adresi yakaladi
                self.esc_core.mem.sii.address_write,    # yazma adresi
                self.esc_core.mem.sii.data_write,       # yazma verisi
                self.esc_core.mem.sii.write_en,         # yazma strobu
                self.esc_core.mem.sii.dgram_end,        # datagram sonu
                self.esc_core.mem.sii_hit_q,            # <- disa aktarilmissa
                self.esc_core.mem.sii_data_q,           # <- disa aktarilmissa
                self.esc_core.mem.sii.busy,             # FSM mesgul
                self.esc_core.mem.sii.start_read,       # okuma komutu
                self.esc_core.mem.sii.word_idx,         # 0..3 - hangi kelime
                self.esc_core.mem.sii.base_addr,        # sabitlenmis adres
                self.esc_core.mem.sii.eeprom_addr,      # master'dan gelen adres
                self.esc_core.mem.sii.data_buffer, # ust baytlar, okuma boyunca
                                                        # dolumu gormek icin

            ],
            # Grup 1: FMMU
            1: [
                self.esc_core.mem.fmmu.any_hit,
                self.esc_core.mem.fmmu.any_would_hit,
                self.esc_core.mem.fmmu.final_phys_addr,
                self.esc_core.mem.fmmu.access_ok,
            ],
            # Grup 2: SyncManager
            2: [
                self.esc_core.mem.sm.any_ecat_sel,
                self.esc_core.mem.sm.final_ecat_bram_addr,
                self.esc_core.mem.sm.ecat_write_en,
                self.esc_core.mem.sm.ecat_read_en,
            ]
        }
        # 2026-12-12: Analyzer VARSAYILAN KAPALI (ANALYZER=1 ile acilir). Kapatinca
        # BRAM/routing congestion azalir -> eth_clocks0_rx 125MHz timing PASS.
        if ANALYZER:
            self.submodules.analyzer = LiteScopeAnalyzer(
                groups       = analyzer_signals,
                depth        = 2048,          # Yakalama derinligi (BRAM yetmezse azaltilabilir)
                clock_domain = "sys",         # Sinyallerin calistigi domain
                samplerate   = sys_clk_freq,  # 50 MHz
                csr_csv      = "analyzer.csv" # Yazilim icin dosya
            )

        # NOT: analyzer_rx_signals, eski liteeth API'sine (rx.datapath,
        # link_state_rx) dayaniyor; mevcut liteeth'te yok. Debug icin gerekli
        # degil, bitstream derlemesini engellememesi icin devre disi.
        # analyzer_rx_signals = {
        #     0: [
        #         self.ethphy1.source.valid,
        #         self.ethphy1.source.ready,
        #         self.ethphy1.source.data,
        #         self.ethphy1.source.last,
        #         self.ethphy1.rx.datapath.rx_ctl,
        #         self.ethphy1.rx.datapath.rx_data,
        #         self.ethphy1.rx.datapath.source.valid,
        #         self.ethphy1.link_state_rx.link_up,
        #         self.ethphy1.link_state_rx.link_100M,
        #         self.ethphy1.link_state_rx.link_1G,
        #     ],
        # }

        #self.submodules.analyzer_rx = LiteScopeAnalyzer(
        #    groups       = analyzer_rx_signals,
        #    depth        = 2048,
        #    clock_domain = "ethphy1_eth_rx",   # <- kritik parametre
        #    samplerate   = 25e6,
        #    csr_csv      = "analyzer_rx.csv"
        #)



        link0_sys = Signal()
        link1_sys = Signal()

        # ------------------------------------------------------------------
        # LINK DURUMU — DINAMIK (inband_status, RGMII in-band signaling)
        # ------------------------------------------------------------------
        # 2026-12-08: STATIK link0=1/link1=0 kablo PHY1'de ise YANLIS.
        # inband_status (RGMII in-band: link/speed/duplex) ile hangi PHY'de
        # kablo oldugunu otomatik tespit et. PHY0 oncelikli (ikisi de up ise
        # PHY0 kullanilir). Boylece kablo PHY0 veya PHY1'de olsa da calisir.
        # ------------------------------------------------------------------
        self.specials += [
            MultiReg(self.ethphy0.rx.inband_status.fields.link_status, link0_sys),
            MultiReg(self.ethphy1.rx.inband_status.fields.link_status, link1_sys),
        ]

        self.comb += [
            # 2026-12-09: STATIK routing — kablo PHY0'da. inband_status
            # (RGMII in-band) guvenilmez oldugu icin dinamik link tespiti
            # ESC girisine yanlis PHY yonlendiriyordu (Rx=0). PHY0 sabit.
            self.router.link0.eq(1),
            self.router.link1.eq(0),
        ]

        #self.comb += [
        #    self.router.link0.eq(self.ethphy0.link_state_rx.link_up), #self.phy_init.link0_up),
        #    self.router.link1.eq(self.ethphy1.link_state_rx.link_up), #self.phy_init.link1_up),
        #]

        self.comb += [
            self.esc_core.mem.regs.link0_up.eq(self.router.link0),
            self.esc_core.mem.regs.link1_up.eq(self.router.link1),
            self.esc_core.mem.regs.loop0_closed.eq(self.router.loop0_closed),
            self.esc_core.mem.regs.loop1_closed.eq(self.router.loop1_closed),
        ]

        #self.comb += [
        #    debug_j1[0].eq(self.ethphy0.tx.tx_phase),   # RXC, FPGA pin J1
        #    debug_j1[1].eq(self.ethphy0.tx.tx_active),     # RX_CTL, FPGA pin J2
        #    debug_j1[2].eq(self.ethphy0.tx.tx_nibble[0]), # RXD0, FPGA pin K2
        #    debug_j1[3].eq(self.ethphy0.tx.tx_nibble[1]), # RXD1, FPGA pin J3
        #    debug_j1[4].eq(self.ethphy0.tx.tx_nibble[2]), # RXD2, FPGA pin K1
        #    debug_j1[5].eq(self.ethphy0.tx.tx_nibble[3]), # RXD3, FPGA pin K3
        #]

        if DEBUG_PINS_ENABLE:
            self.comb += [
                # RX PHY stream
                debug_j2[0].eq(self.ethphy1.source.valid),
                debug_j2[1].eq(self.ethphy1.source.ready),
                debug_j2[2].eq(
                    self.ethphy1.source.valid & self.ethphy1.source.ready
                ),

                # speed: 00 = 10M, 01 = 100M, 10 = 1000M
                #debug_j2[3].eq(self.ethphy1.speed[0]),
                #debug_j2[4].eq(self.ethphy1.speed[1]),

                # Ethernet frame'inin son bayti
                debug_j2[5].eq(self.ethphy1.source.last),
            ]


        #self.comb += [
            # J3: frame'in ESC icine girdigi an.
        #    debug_j3[0].eq(self.esc_core.sink.valid),
        #    debug_j3[1].eq(self.esc_core.sink.ready),
        #    debug_j3[2].eq(self.esc_core.sink.valid & self.esc_core.sink.ready),
        #    debug_j3[3].eq(self.esc_core.sink.last),

            # J3: ESC islemden sonra frame'i gercekten veriyor mu.
         #   debug_j3[4].eq(self.esc_core.source.valid),
         #   debug_j3[5].eq(self.esc_core.source.last),



            # J4: TX stream'i hangi PHY gercekten aliyor.
          #  debug_j4[0].eq(self.ethphy1.sink.valid),
          #  debug_j4[1].eq(self.ethphy1.sink.ready),
          #  debug_j4[2].eq(self.ethphy1.sink.valid & self.ethphy1.sink.ready),

           # debug_j4[3].eq(self.ethphy0.sink.valid),
           # debug_j4[4].eq(self.ethphy0.sink.ready),
           # debug_j4[5].eq(self.ethphy0.sink.valid & self.ethphy1.sink.ready),
       # ]

        if DEBUG_PINS_ENABLE:
            self.comb += [
                # --- Komutun alt 4 bitini cikar (DG_CMD) ---
                debug_j3[0].eq(self.esc_core.pu.dbg_cmd[0]),
                debug_j3[1].eq(self.esc_core.pu.dbg_cmd[1]),
                debug_j3[2].eq(self.esc_core.pu.dbg_cmd[2]),
                debug_j3[3].eq(self.esc_core.pu.dbg_cmd[3]),

                # --- Okunan uzunlugun alt 4 bitini cikar (DG_LEN) ---
                debug_j4[0].eq(self.esc_core.pu.dbg_dg_len[0]),
                debug_j4[1].eq(self.esc_core.pu.dbg_dg_len[1]),
                debug_j4[2].eq(self.esc_core.pu.dbg_dg_len[2]),
                debug_j4[3].eq(self.esc_core.pu.dbg_dg_len[3]),
            ]


        if DEBUG_PINS_ENABLE:
            self.comb += [
                # Gercek TX handshake PHY1
                debug_j5[0].eq(self.ethphy1.sink.valid),
                debug_j5[1].eq(self.ethphy1.sink.ready),
                debug_j5[2].eq(
                    self.ethphy1.sink.valid & self.ethphy1.sink.ready
                ),

                # Gercek TX handshake PHY0
                debug_j5[3].eq(self.ethphy0.sink.valid),
                debug_j5[4].eq(self.ethphy0.sink.ready),
                debug_j5[5].eq(
                    self.ethphy0.sink.valid & self.ethphy0.sink.ready
                ),
            ]


        # debug_j6 KALDIRILDI (T2 cakismasi). Link durumu debug_j14'te.


        if DEBUG_PINS_ENABLE:
            self.specials += [
                DDROutput(
                    clk = ClockSignal("sys"),            # FIFO okuma clock domain'i
                    i1  = 1,
                    i2  = 0,
                    o   = debug_j7[4]                    # Temiz clock'u pin 5'e cikar
                )
            ]

            self.comb += [
                # ESC girisindeki GERCEK verinin alt 4 bitini cikar
                debug_j7[0].eq(self.esc_core.pu.dbg_state[0]),
                debug_j7[1].eq(self.esc_core.pu.dbg_state[1]),
                debug_j7[2].eq(self.esc_core.pu.dbg_state[2]),
                debug_j7[3].eq(self.esc_core.pu.dbg_state[3]),
            ]

            self.comb += [
                debug_j8[0].eq(self.phy_init.mdio.mdc),
                debug_j8[1].eq(self.phy_init.mdio.mdio_i)
            ]

        # ===================================================================
        # J9..J16: ek debug kanallari (16 konnektor tamami kullanilir)
        # ===================================================================
        # 2026-12-12 TANILAMA: FcsReplacer son-byte yakalama degerleri.
        # J9[0..5]+J10[0..1] = dbg_frame_len (8 bit)
        # J11[0..5]+J12[0..1] = dbg_crc_byte (8 bit)
        # J13[0..5]+J14[0..1] = dbg_idx (8 bit)
        # 2026-12-13 FANOUT IZOLASYONU: ANALYZER=0 (varsayilan) iken bu debug pinleri
        # 0'a surulur -> dbg_crc_byte/dbg_idx/dbg_frame_len OLU -> crc_byte/idx SADECE
        # source.data'ya gider (tek tuketici). Boylece crc_byte'in IO ring'e fanout'unun
        # HARDCODE veri yolunu bozup bozmadigi izole edilir. ANALYZER=1 ile geri acilir.
        if DEBUG_PINS_ENABLE:
            if ANALYZER and not FCS_NONE and not ESC_BYPASS:
                fcs = self.router.fcs
                self.comb += [debug_j9[i].eq(fcs.dbg_frame_len[i]) for i in range(6)]
                self.comb += [debug_j10[i].eq(fcs.dbg_frame_len[6 + i]) for i in range(2)]
                self.comb += [debug_j10[i].eq(0) for i in range(2, 6)]
                self.comb += [debug_j11[i].eq(fcs.dbg_crc_byte[i]) for i in range(6)]
                self.comb += [debug_j12[i].eq(fcs.dbg_crc_byte[6 + i]) for i in range(2)]
                self.comb += [debug_j12[i].eq(0) for i in range(2, 6)]
                self.comb += [debug_j13[i].eq(fcs.dbg_idx[i]) for i in range(6)]
                self.comb += [debug_j14[i].eq(fcs.dbg_idx[6 + i]) for i in range(2)]
                self.comb += [debug_j14[i].eq(0) for i in range(2, 6)]
            else:
                self.comb += [debug_j9[i].eq(0) for i in range(6)]
                self.comb += [debug_j10[i].eq(0) for i in range(6)]
                self.comb += [debug_j11[i].eq(0) for i in range(6)]
                self.comb += [debug_j12[i].eq(0) for i in range(6)]
                self.comb += [debug_j13[i].eq(0) for i in range(6)]
                self.comb += [debug_j14[i].eq(0) for i in range(6)]

            # J15: komut kodu (dbg_cmd) alt 6 bit
            self.comb += [debug_j15[i].eq(self.esc_core.pu.dbg_cmd[i]) for i in range(6)]

            # J16: FSM durumu (dbg_state) alt 6 bit
            self.comb += [debug_j16[i].eq(self.esc_core.pu.dbg_state[i]) for i in range(6)]


from litex.build.generic_platform import Subsignal, Pins, IOStandard


def strip_mdio(platform, resource_name="eth"):
    """mdio/mdc/rst_n'yi eth resource'larindan kaldir; boylece liteeth PHY
    kendi MDIO'sunu olusturmaz ve rst_n'i surmez. MDIO/rst_n yonetimi
    custom ColorlightAutoPHYConfig (eth_mdio_shared: T2/P3/P5) tarafindan
    yapilir."""
    new_available = []
    for res in platform.constraint_manager.available:
        if res[0] == resource_name:
            res = tuple(
                x for x in res
                if not (isinstance(x, Subsignal) and x.name in ("mdio", "mdc", "rst_n"))
            )
        new_available.append(res)
    platform.constraint_manager.available = new_available

from litex.build.generic_platform import Pins, IOStandard

DEBUG_PINS = (0, 1, 2, 4, 5, 6)

def add_debug_hub75_resources(platform):
    debug_io = []

    for connector_number in range(1, 17):
        connector = "j{}".format(connector_number)

        pins = " ".join(
            "{}:{}".format(connector, pin_number)
            for pin_number in DEBUG_PINS
        )

        debug_io.append((
            "debug_{}".format(connector),
            0,
            Pins(pins),
            IOStandard("LVCMOS33"),
        ))

    platform.add_extension(debug_io)



def main():
    # Revision 8.2 pinout olarak 6.0 ile aynidir; litex-boards 8.2'yi
    # tanimadigi icin "6.0" kullaniyoruz (ayni pinout).
    platform = colorlight_5a_75e.Platform(revision="6.0")
    strip_mdio(platform)          # <- SoC olusturmadan ONCE
    soc = EtherCATSoC(platform)
    builder = Builder(soc, output_dir="build_esc")
    # NEXTPNR_SEED env var ile placement seed degistirilebilir (varsayilan 1).
    # FCS/frame yolu placement'a duyarli oldugu icin farkli seed denenebilir.
    seed = int(os.environ.get("NEXTPNR_SEED", "1"))
    print("NEXTPNR_SEED = %d" % seed)
    builder.build(seed=seed)


if __name__ == "__main__":
    main()
