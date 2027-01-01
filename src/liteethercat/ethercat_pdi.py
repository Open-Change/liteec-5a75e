#!/usr/bin/env python3
"""
ethercat_pdi.py - BRAM tabanli Process Data Interface (PDI)

2026-12-23 HEDEF (kullanici talebi): GERCEK STEPGEN + SANAL ENCODER.
  - RxPDO'dan step_cmd[4] (counts/s hiz komutu) okunur (offset 24..39)
  - Her eksen icin StepGenAxis (ethercat_stepgen.py):
      fractional accumulator -> puls/dir (DIRSETUP/DIRHOLD/STEPLEN/STEPSPACE)
      -> sanal encoder puls kenarlarini sayar -> enc_count / step_pos_fb
  - TxPDO'ya enc_count[4] (8..23) ve step_pos_fb[4] (24..39) yazilir
  - GPIO: gpio_out -> gpio_in echo (offset 2..7)
  - status_word = 0x1B (offset 0..1)
  - wd_counter: her PDI turunda artan 16-bit sayac (offset 40..41)

2026-12-24 EKLEME (kullanici: "sanal ve real encoder A B Z okuma pinleri olacak"):
  - GERCEK (A/B/Z) encoder x 4 eklendi (RealEncoder, x4 quadrature).
  - enc_ctrl bit duzeni: bit0..3 reset, bit4..7 index_en, bit8..11 real_sel.
  - enc_count[i] = real_sel[i] ? gercek encoder : sanal encoder (stepgen).
  - step_pos_fb[4] = stepgen pozisyonu (sanal, degismedi).

2026-12-24 EKLEME (M4 - PWM URETECI, litexcnc pwm.py referansli):
  - RxPDO pwm_duty[5] (offset 8..17, 16-bit LE, 0..10000 = %0..%100) ve
    pwm_enable (offset 18, bit0..4) latch edilir.
  - 5 kanal PWM: ortak sayac, period = sys_clk_freq / 1000 Hz = 20000 cycle
    (20 MHz), width = duty * 2 -> 1 kHz PWM.
  - pwm_out[i] = pwm_enable[i] & wd_ok & (cnt < width)  (watchdog failsafe).
  - Cikislar ethercat_soc.py'de J1/J2 (OUTPUT buffer) pinlerine baglanir.

TxPDO yerlesimi (42 byte, HEDEF v2):
  0..1   status_word (0x1B, 0x00)
  2..7   gpio_in (echo)
  8..23  enc_count[4]   (4 x 32-bit LE)
  24..39 step_pos_fb[4] (4 x 32-bit LE)
  40..41 wd_counter     (16-bit LE)

Lisans: GPL-3.0
"""

from migen import *
from ethercat_stepgen import StepGenAxis, RealEncoder
from ethercat_pwm import PwmGenerator


class ProcessDataInterface(Module):
    """BRAM tabanli PDI: RxPDO -> stepgen/encoder -> TxPDO."""

    # TxPDO status byte (offset 0)
    # LITEEC_GSTAT_OP|WD_OK|LINK0|LINK1 = 0x01|0x02|0x08|0x10 = 0x1B
    STATUS_BYTE = 0x1B

    def __init__(self, sm2_addr=0x1100, sm3_addr=0x1180, pdo_size=64,
                 tx_size=None,
                 sys_clk_freq=20e6,
                 dirsetup_ns=10000, dirhold_ns=10000,
                 steplen_ns=5000, stepspace_ns=5000,
                 wd_timeout_ms=100):
        # 2026-12-26 EKLEME: RX ve TX PDO boyutlari artik FARKLI olabilir.
        #   pdo_size = RxPDO (SM2) byte sayisi (43: pwm_invert dahil)
        #   tx_size  = TxPDO (SM3) byte sayisi (42)
        # NEDEN: TX dongusu de pdo_size kullanirsa son byte (cnt=42) SM3'un
        # 42 byte'lik alani DISINA yazilir -> proc_inside_buffer=0 ->
        # proc_last_data_byte hic tetiklenmez -> 3-buffer rotasyonu olmaz ->
        # master bayat veri okur (op-state=0). tx_size=None ise pdo_size.
        if tx_size is None:
            tx_size = pdo_size
        # ------------------------------------------------------------------
        # SM proc arayuzu (EtherCATSyncManagerManager'a baglanir)
        # ------------------------------------------------------------------
        self.proc_addr          = Signal(13)
        self.proc_read_en       = Signal()
        self.proc_write_en      = Signal()
        self.proc_data_valid    = Signal()
        self.proc_last_data_byte = Signal()

        # BRAM'den okunan / BRAM'e yazilacak veri
        self.proc_data_in       = Signal(8)
        self.proc_data_out      = Signal(8)

        # ------------------------------------------------------------------
        # Kontrol
        # ------------------------------------------------------------------
        self.enable = Signal(reset=1)
        # 2026-12-17 DUZELTME (SM3 3-buffer rotasyon yarisi):
        # busy=1 iken (SM3'te okunmamis veri var veya master okuyor) PDI yeni
        # tur baslatmaz. Boylece PDI master'in okudugu buffer'a yazmaz.
        # ethercat_top.py: pdi.busy.eq(mem.sm.channels[3].pdi_busy)
        self.busy = Signal()
        # 2026-12-17 DUZELTME (PDI byte 0 = 0 sorunu):
        # net_busy=1 iken (master frame'i: logical_read_stb / phys_read_stb /
        # net write) bellek mux'u network'e oncelik verir ve PDI'nin adresi
        # DUSER -> PDI yanlis veri okur. Bu yuzden PDI her byte erisimini
        # network bosalana kadar bekletir (gercek ESC arbiter davranisi).
        # ethercat_top.py: pdi.net_busy.eq(mem.net_busy)
        self.net_busy = Signal()

        # ------------------------------------------------------------------
        # 2026-12-24 EKLEME (soru.txt Seviye 8 - FPGA watchdog failsafe):
        # Master SM3'u (TxPDO) okumayi keserse (link kopmasi / master olumu /
        # LinuxCNC kapanmasi) wd_timeout_ms icinde wd_ok=0 olur ve TUM
        # cikislar GUVENLI DURUMA alinir:
        #   - stepgen enable = 0, step_cmd = 0  -> puls uretilmez
        #   - gpio_in echo = 0                  -> master 0 gorur
        # Boylece master koptugunda eksenler son komutla hareket etmeye
        # devam ETMEZ (comp tarafi failsafe'i master koptugunda FPGA'ya
        # ulasamaz; bu yuzden watchdog FPGA icinde olmalidir).
        # master_read: SM3 kanalinin ecat_read_active strobu (ethercat_top.py)
        # ------------------------------------------------------------------
        self.master_read = Signal()
        wd_cycles = int(sys_clk_freq * wd_timeout_ms / 1000)
        if wd_cycles < 2:
            wd_cycles = 2
        wd_rd_d = Signal()
        # reset=wd_cycles -> baslangicta watchdog ZAMAN ASIMI (cikislar kapali)
        wd_cnt  = Signal(max=wd_cycles + 1, reset=wd_cycles)
        wd_ok   = Signal()
        self.wd_ok = wd_ok
        self.sync += [
            wd_rd_d.eq(self.master_read),
            If(self.master_read & ~wd_rd_d,
                wd_cnt.eq(0),
            ).Elif(wd_cnt != wd_cycles,
                wd_cnt.eq(wd_cnt + 1),
            ),
            wd_ok.eq(wd_cnt != wd_cycles),
        ]

        # ------------------------------------------------------------------
        # Dahili durum
        # ------------------------------------------------------------------
        cnt     = Signal(7)      # 0..pdo_size-1
        rx_byte = Signal(8)
        # 2026-12-17 TESHIS: sim'de byte 0 sorunu icin disa acildi
        self.cnt = cnt
        self.rx_byte = rx_byte

        # ------------------------------------------------------------------
        # 2026-12-23: 4 x StepGenAxis (gercek stepgen + sanal encoder)
        # ------------------------------------------------------------------
        stepgen = []
        for i in range(4):
            sg = StepGenAxis(sys_clk_freq=sys_clk_freq,
                             dirsetup_ns=dirsetup_ns,
                             dirhold_ns=dirhold_ns,
                             steplen_ns=steplen_ns,
                             stepspace_ns=stepspace_ns)
            self.submodules += sg
            stepgen.append(sg)
        self.stepgen = stepgen

        # RxPDO'dan latilan komutlar
        step_cmd_shadow = Array([Signal(8) for _ in range(16)])
        step_cmd_active = [Signal((32, True)) for _ in range(4)]
        step_enable_reg = Signal(8)
        enc_ctrl_shadow = Array([Signal(8) for _ in range(2)])
        enc_ctrl_reg    = Signal(16)
        wd_counter      = Signal(16)

        # ------------------------------------------------------------------
        # 2026-12-31 EKLEME: GPIO (48 out + 48 in) FIZIKSEL PIN DESTEGI
        # ------------------------------------------------------------------
        # ONCEKI DURUM: gpio_out[48] (RxPDO offset 2..7) hicbir pad'e
        # surulmuyordu (DEBUG_PINS_ENABLE=0) ; gpio_in[48] = gpio_out echo'su.
        # YENI: pin.json "gpio" bolumu ile ADLANDIRILMIS IO pinleri:
        #   { "index": 4, "name": "spindle-cw", "pin": "j1:2", "dir": "out" }
        #   { "index": 0, "name": "alarm-x",    "pin": "j13:0", "dir": "in" }
        # - gpio_out_reg : RxPDO offset 2..7'den latilan 48-bit (fiziksel cikis)
        # - gpio_out_safe: wd_ok=0 -> 0 (watchdog failsafe)
        # - gpio_in[i]   : gercek giris pad degeri (SoC baglar)
        # - gpio_in_real_mask[i] = 1 -> gpio_in[i] kullanilir (echo DEGIL)
        #   mask=0 -> ESKI DAVRANIS: gpio_in = gpio_out echo (loopback testi
        #   bozulmaz; pin.json'da "in" olarak TANIMLANMAYAN indeksler echo kalir)
        gpio_out_shadow = Array([Signal(8) for _ in range(6)])
        gpio_out_reg    = Signal(48)
        self.gpio_out      = gpio_out_reg
        self.gpio_out_safe = Signal(48)
        self.gpio_in       = [Signal() for _ in range(48)]
        self.gpio_in_real_mask = Signal(48)
        self.comb += self.gpio_out_safe.eq(Mux(wd_ok, gpio_out_reg, 0))

        # ------------------------------------------------------------------
        # 2026-12-24 EKLEME: GERCEK (A/B/Z) ENCODER x 4
        # Kullanici: "sanal ve real encoder A B Z okuma pinleri olacak"
        # SANAL encoder = StepGenAxis.enc_count (stepgen puls sayimi) - mevcut
        # GERCEK encoder = RealEncoder (A/B/Z pinleri) - YENI
        # enc_ctrl bit duzeni (16 bit):
        #   bit0..3  = reset[0..3]     (enc-0N-ctrl)
        #   bit4..7  = index_en[0..3]  (axis-0N-index-enable)
        #   bit8..11 = real_sel[0..3]  (enc-0N-real-sel) 0=sanal 1=gercek
        # enc_count[i] = real_sel[i] ? real_enc[i].count : stepgen[i].enc_count
        # ------------------------------------------------------------------
        real_enc = []
        for i in range(4):
            re = RealEncoder()
            self.submodules += re
            real_enc.append(re)
        self.real_enc = real_enc
        # pin baglantilari (ethercat_soc.py: pdi.enc_a/b/z[i])
        self.enc_a = [Signal() for _ in range(4)]
        self.enc_b = [Signal() for _ in range(4)]
        self.enc_z = [Signal() for _ in range(4)]

        # secilen encoder sayaci (TxPDO enc_count alani)
        enc_count_sel = [Signal((32, True)) for _ in range(4)]

        # stepgen + real encoder girisleri
        # 2026-12-24: wd_ok=0 (master okumayi kesti) -> enable=0, step_cmd=0
        for i in range(4):
            self.comb += [
                stepgen[i].step_cmd.eq(Mux(wd_ok, step_cmd_active[i], 0)),
                stepgen[i].enable.eq(step_enable_reg[i] & wd_ok),
                # reset: eksen basina (bit0..3)
                stepgen[i].enc_reset.eq(enc_ctrl_reg[i]),
                # gercek encoder
                real_enc[i].pin_A.eq(self.enc_a[i]),
                real_enc[i].pin_B.eq(self.enc_b[i]),
                real_enc[i].pin_Z.eq(self.enc_z[i]),
                real_enc[i].reset.eq(enc_ctrl_reg[i]),
                real_enc[i].index_en.eq(enc_ctrl_reg[4 + i]),
                # enc_count = real_sel ? gercek : sanal
                enc_count_sel[i].eq(Mux(enc_ctrl_reg[8 + i],
                                        real_enc[i].count,
                                        stepgen[i].enc_count)),
            ]

        # ------------------------------------------------------------------
        # 2026-12-24 EKLEME (M4 - kullanici: "spindle cmd => linuxcnc tarafindan
        # duty oranina ve frekansa cevrilmesi gerekmez mi? yoksa bu olayi FPGA
        # icinde yapilacak ise yap"):
        # 5 KANAL PWM URETECI (ethercat_pwm.PwmGenerator; litexcnc
        # firmware/modules/pwm.py PwmPdmModule referans alindi).
        #
        # RxPDO (liteec_pdo.h):
        #   pwm_duty[5] : offset 8..17  (5 x 16-bit LE, 0..10000 = %0..%100)
        #   pwm_enable  : offset 18     (bit0..4)
        #
        # Duty -> width:  duty 0..10000, period = sys_clk_freq / PWM_FREQ_HZ
        #   width = duty * period / 10000
        #   20 MHz / 1000 Hz = 20000 cycle -> width = duty * 2
        #   (FoXCNC'te pwm-freq = 1000 Hz idi -> ayni frekans)
        #
        # Guvenlik: wd_ok=0 (master okumayi kesti) -> pwm_enable maskelenir,
        #   cikislar 0 (spindle durur). stepgen/gpio failsafe ile ayni mantik.
        # ------------------------------------------------------------------
        PWM_FREQ_HZ = 1000
        pwm_duty_shadow = Array([Signal(8) for _ in range(10)])
        pwm_duty_reg    = [Signal(16) for _ in range(5)]
        pwm_enable_reg  = Signal(8)
        # 2026-12-26 EKLEME (litexcnc invert-output): RxPDO offset 42
        # bit0..4 = pwm-00..04 invert (PwmGenerator.invert[i] -> XOR)
        pwm_invert_reg  = Signal(8)
        # 2026-12-24 DUZELTME (litexcnc pwmdirection): PWM yonu RxPDO `dir`
        # alanindan gelir (offset 20..21, bit4..8 = LITEEC_DIR_PWM(0..4)).
        # Kanal 0 (spindle) icin dir bit4 kullanilir.
        dir_shadow      = Array([Signal(8) for _ in range(2)])
        dir_reg         = Signal(16)
        # disa acilan PWM cikislari (ethercat_soc.py -> J1/J2 pinleri)
        self.submodules.pwm = pwm = PwmGenerator(
            sys_clk_freq=sys_clk_freq, freq_hz=PWM_FREQ_HZ, channels=5)
        self.pwm_out    = pwm.out
        self.pwm_dir    = pwm.dir_out
        self.pwm_period = pwm.period
        self.pwm_mul    = pwm.mul
        # test/tani icin disa acilir
        self.pwm_duty_reg   = pwm_duty_reg
        self.pwm_enable_reg = pwm_enable_reg
        self.pwm_invert_reg = pwm_invert_reg
        self.dir_reg        = dir_reg
        self.comb += [
            pwm.wd_ok.eq(wd_ok),
        ]
        for i in range(5):
            self.comb += [
                pwm.duty[i].eq(pwm_duty_reg[i]),
                pwm.enable[i].eq(pwm_enable_reg[i]),
                # yon: dir alani bit (4+i)  (LITEEC_DIR_PWM(i))
                pwm.dir_in[i].eq(dir_reg[4 + i]),
                # 2026-12-26: invert (RxPDO offset 42 bit i)
                pwm.invert[i].eq(pwm_invert_reg[i]),
            ]

        # ------------------------------------------------------------------
        # TxPDO byte secici (42 byte)
        # ------------------------------------------------------------------
        tx_bytes = []
        tx_bytes.append(self.STATUS_BYTE)   # 0: status_word low
        tx_bytes.append(0x00)               # 1: status_word high
        # 2026-12-31: gpio_in[48] = bit bazli secim:
        #   gpio_in_real_mask[i]=1 -> gercek giris pad'i (pin.json "in")
        #   mask=0                 -> gpio_out_reg[i] ECHO'su (GERCEK loopback)
        # 2026-12-31 DUZELTME: onceden rx_byte[i%8] kullaniliyordu (RxPDO'nun
        #   son bayti = pwm_invert) -> pratikte HEP 0 donuyordu; dokumanlar
        #   "gpio_out echo" diyordu. Artik gercek gpio_out_reg biti yansitilir
        #   -> pin.json'da "in" TANIMLANMAYAN indeksler (35..47) icin
        #   gpio-out-NN=1 -> gpio-in-NN=TRUE (latch dogrulamasi yapilabilir).
        gpio_in_sel = Signal(48)
        for i in range(48):
            self.comb += gpio_in_sel[i].eq(Mux(
                self.gpio_in_real_mask[i], self.gpio_in[i], gpio_out_reg[i]))
        for b in range(6):
            # 2026-12-24: wd_ok=0 -> gpio_in 0 (guvenli durum)
            tx_bytes.append(Mux(wd_ok, gpio_in_sel[8 * b:8 * b + 8], 0))  # 2..7
        for i in range(4):
            for b in range(4):
                # 2026-12-24: secilen encoder (sanal veya gercek)
                tx_bytes.append(enc_count_sel[i][8*b:8*b+8])   # 8..23
        for i in range(4):
            for b in range(4):
                tx_bytes.append(stepgen[i].pos_fb[8*b:8*b+8])      # 24..39
        tx_bytes.append(wd_counter[0:8])    # 40
        tx_bytes.append(wd_counter[8:16])   # 41

        self.comb += [
            self.proc_data_out.eq(
                Mux(cnt < len(tx_bytes), Array(tx_bytes)[cnt], 0)
            )
        ]

        # ------------------------------------------------------------------
        # FSM: IDLE -> READ -> WAIT_READ -> WRITE -> WAIT_WRITE -> ...
        # ------------------------------------------------------------------
        self.submodules.fsm = fsm = FSM(reset_state="IDLE")

        fsm.act("IDLE",
            If(self.enable & ~self.busy,
                NextValue(cnt, 0),
                NextState("READ"),
            )
        )

        # RxPDO byte oku (SM2)
        # 2026-12-17: network erisimi varken (net_busy) bekle -> adres dusmez.
        fsm.act("READ",
            If(~self.net_busy,
                self.proc_addr.eq(sm2_addr + cnt),
                self.proc_read_en.eq(1),
                NextState("WAIT_READ"),
            )
        )

        # BRAM okuma gecikmesi (1-2 cevrim)
        # 2026-12-17 DUZELTME: ESCMemory okuma gecikmesi 2 cevrim
        # (bram_read_addr_reg + rd_port sync). Eski kod tek cevrimde
        # ornekliyordu -> rx_byte = RxPDO[cnt-1] (1 byte geri) -> TxPDO
        # echo'su kayiyordu. WAIT_READ2 eklendi.
        fsm.act("WAIT_READ",
            NextState("WAIT_READ2"),
        )

        fsm.act("WAIT_READ2",
            NextValue(rx_byte, self.proc_data_in),
            # 2026-12-23: step_cmd baytlari (24..39) -> shadow
            # 2026-12-23 DUZELTME: fsm.act() icinde duz .eq() KOMBINASYONEL
            # atama uretir (Migen: always @(*) + default 0). Bu yuzden
            # step_enable_reg / step_cmd_active / enc_ctrl_reg yalnizca
            # cnt==19/39/41 cevriminde 1 clock gecerli oluyordu -> stepgen
            # enable=0 goruyor, puls uretilmiyordu (enc_count=0).
            # Register icin NextValue() kullanilir.
            Case(cnt, {24 + i: NextValue(step_cmd_shadow[i], self.proc_data_in)
                       for i in range(16)}),
            # step_enable (19)
            If(cnt == 19,
                NextValue(step_enable_reg, self.proc_data_in),
            ),
            # 2026-12-24 M4: pwm_duty[5] (8..17) -> shadow, pwm_enable (18)
            # (step_cmd ile ayni desen: son bayt okunurken commit edilir)
            Case(cnt, {8 + i: NextValue(pwm_duty_shadow[i], self.proc_data_in)
                       for i in range(10)}),
            If(cnt == 17,
                NextValue(pwm_duty_reg[0],
                          Cat(pwm_duty_shadow[0], pwm_duty_shadow[1])),
                NextValue(pwm_duty_reg[1],
                          Cat(pwm_duty_shadow[2], pwm_duty_shadow[3])),
                NextValue(pwm_duty_reg[2],
                          Cat(pwm_duty_shadow[4], pwm_duty_shadow[5])),
                NextValue(pwm_duty_reg[3],
                          Cat(pwm_duty_shadow[6], pwm_duty_shadow[7])),
                NextValue(pwm_duty_reg[4],
                          Cat(pwm_duty_shadow[8], self.proc_data_in)),
            ),
            If(cnt == 18,
                NextValue(pwm_enable_reg, self.proc_data_in),
            ),
            # 2026-12-26 EKLEME: pwm_invert (RxPDO offset 42, bit0..4)
            If(cnt == 42,
                NextValue(pwm_invert_reg, self.proc_data_in),
            ),
            # 2026-12-31 EKLEME: gpio_out[48] (RxPDO offset 2..7) -> latch
            # (pwm_duty ile ayni desen: son bayt okunurken commit edilir)
            Case(cnt, {2 + i: NextValue(gpio_out_shadow[i], self.proc_data_in)
                       for i in range(6)}),
            If(cnt == 7,
                NextValue(gpio_out_reg,
                          Cat(gpio_out_shadow[0], gpio_out_shadow[1],
                              gpio_out_shadow[2], gpio_out_shadow[3],
                              gpio_out_shadow[4], self.proc_data_in)),
            ),
            # 2026-12-24 DUZELTME: dir alani (offset 20..21) -> PWM yonu
            # (bit4..8 = LITEEC_DIR_PWM(0..4); bit0..3 stepgen icin, PDI
            #  stepgen'i kendi dir'ini uretir -> kullanilmaz)
            If(cnt == 20,
                NextValue(dir_shadow[0], self.proc_data_in),
            ),
            If(cnt == 21,
                NextValue(dir_shadow[1], self.proc_data_in),
                NextValue(dir_reg, Cat(dir_shadow[0], self.proc_data_in)),
            ),
            # enc_ctrl (40..41)
            If(cnt == 40,
                NextValue(enc_ctrl_shadow[0], self.proc_data_in),
            ),
            If(cnt == 41,
                NextValue(enc_ctrl_shadow[1], self.proc_data_in),
                NextValue(enc_ctrl_reg,
                          Cat(enc_ctrl_shadow[0], self.proc_data_in)),
            ),
            # step_cmd commit: son bayt (39) okunduktan sonra
            If(cnt == 39,
                NextValue(step_cmd_active[0],
                          Cat(step_cmd_shadow[0], step_cmd_shadow[1],
                              step_cmd_shadow[2], step_cmd_shadow[3])),
                NextValue(step_cmd_active[1],
                          Cat(step_cmd_shadow[4], step_cmd_shadow[5],
                              step_cmd_shadow[6], step_cmd_shadow[7])),
                NextValue(step_cmd_active[2],
                          Cat(step_cmd_shadow[8], step_cmd_shadow[9],
                              step_cmd_shadow[10], step_cmd_shadow[11])),
                NextValue(step_cmd_active[3],
                          Cat(step_cmd_shadow[12], step_cmd_shadow[13],
                              step_cmd_shadow[14], self.proc_data_in)),
            ),
            NextState("WRITE"),
        )

        # TxPDO byte yaz (SM3)
        # 2026-12-17: network write varken bekle -> PDI write'i ezilmez.
        fsm.act("WRITE",
            If(~self.net_busy,
                # 2026-12-26: TX yazma yalnizca cnt < tx_size iken (SM3 siniri).
                # pdo_size (RX) > tx_size (TX) olabilir (pwm_invert eklendi).
                If(cnt < tx_size,
                    self.proc_addr.eq(sm3_addr + cnt),
                    self.proc_write_en.eq(1),
                    self.proc_data_valid.eq(1),
                    self.proc_last_data_byte.eq(cnt == (tx_size - 1)),
                ),
                NextState("WAIT_WRITE"),
            )
        )

        # Sonraki byte veya basa don
        fsm.act("WAIT_WRITE",
            If(cnt == (pdo_size - 1),
                NextValue(wd_counter, wd_counter + 1),
                NextState("IDLE"),
            ).Else(
                NextValue(cnt, cnt + 1),
                NextState("READ"),
            )
        )
