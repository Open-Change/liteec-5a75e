#!/usr/bin/env python3
"""
ethercat_pwm.py - PWM URETECI (5 kanal) - liteethercat

2026-12-24 EKLEME (M4 - kullanici: "spindle cmd => linuxcnc tarafindan duty
oranina ve frekansa cevrilmesi gerekmez mi? yoksa bu olayi FPGA icinde
yapilacak ise yap").

REFERANS: litexcnc/firmware/modules/pwm.py (PwmPdmModule)
  - counter / width / period / enable mantigi ayni
  - litexcnc'te period ve width MMIO (CSR) uzerinden yazilir; bu projede
    degerler EtherCAT RxPDO icinde gelir (pwm_duty[5], pwm_enable).

PDO sozlesmesi (include/liteec_pdo.h):
  pwm_duty[5] : RxPDO offset 8..17  (5 x 16-bit LE, 0..10000 = %0..%100)
  pwm_enable  : RxPDO offset 18     (bit0..4)

Duty -> width:
  period = sys_clk_freq / freq_hz        (20 MHz / 1000 Hz = 20000 cycle)
  width  = duty * period / 10000         (20 MHz'de width = duty * 2)
  duty 0      -> width 0      -> cikis hep 0
  duty 10000  -> width 20000  -> cikis hep 1 (%100)

Guvenlik (watchdog failsafe):
  wd_ok = 0 (master SM3 okumayi kesti) -> tum PWM cikislari 0 (spindle durur).
  stepgen/gpio failsafe ile ayni mantik (ethercat_pdi.py).

Lisans: GPL-3.0
"""

from migen import *


class PwmGenerator(Module):
    """N kanal PWM ureteci (ortak sayac, ayni frekans).

    Girisler : duty[i] (16-bit, 0..10000), enable[i] (bit), dir_in[i] (bit),
               wd_ok (bit)
    Cikislar : out[i] (bit)      -> PWM kare dalga (duty)
               dir_out[i] (bit)  -> yon (0 = ileri/CW, 1 = geri/CCW)

    2026-12-24 DUZELTME (litexcnc pwm.py "pwmdirection" tipi):
      litexcnc'te pwmdirection: pads.pwm = duty, pads.direction = isaret.
      Burada da ayni: out[i] duty'yi verir, dir_out[i] yonu verir.
      (single tipte negatif degerde pwm 0 olur; bu projede duty zaten
       |speed-cmd|'den hesaplanir -> out her zaman duty'yi verir.)
    """

    def __init__(self, sys_clk_freq=20e6, freq_hz=1000, channels=5):
        period = int(sys_clk_freq / freq_hz)
        if period < 2:
            period = 2
        # width = duty * mul  (duty 0..10000)
        # 20 MHz / 1000 Hz = 20000 -> mul = 2 (tam, kayipsiz)
        mul = period // 10000
        if mul < 1:
            mul = 1

        self.period = period
        self.mul = mul
        self.channels = channels

        self.duty = [Signal(16) for _ in range(channels)]
        self.enable = [Signal() for _ in range(channels)]
        self.dir_in = [Signal() for _ in range(channels)]
        # 2026-12-26 EKLEME (litexcnc pwm.py invert-output):
        #   output_function(pads, value, direction, invert) ->
        #     pads.pwm.eq(value ^ invert) ; pads.direction.eq(direction ^ invert)
        #   enable=0 iken de: output_function(pads, 0, 0, invert) -> pwm=invert
        # => cikislar XOR'lanir (hem pwm hem dir).
        self.invert = [Signal() for _ in range(channels)]
        self.wd_ok = Signal(reset=1)
        self.out = [Signal() for _ in range(channels)]
        self.dir_out = [Signal() for _ in range(channels)]

        cnt = Signal(max=period)

        # Ortak sayac
        self.sync += [
            If(cnt == (period - 1),
                cnt.eq(0),
            ).Else(
                cnt.eq(cnt + 1),
            ),
        ]

        # Kanal cikislari: enable & wd_ok & (cnt < width)
        # Yon: dir_in & wd_ok (watchdog failsafe -> yon de 0)
        # 2026-12-26: invert[i] = 1 ise cikis XOR'lanir (litexcnc uyumu).
        for i in range(channels):
            width = Signal(17)
            self.comb += [
                width.eq(self.duty[i] * mul),
                self.out[i].eq(
                    (self.enable[i] & self.wd_ok & (cnt < width))
                    ^ self.invert[i]),
                self.dir_out[i].eq(
                    (self.dir_in[i] & self.wd_ok) ^ self.invert[i]),
            ]
