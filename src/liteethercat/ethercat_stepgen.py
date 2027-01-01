#!/usr/bin/env python3
"""
ethercat_stepgen.py - Gercek stepgen + sanal encoder (FPGA PDI)

2026-12-23 HEDEF (kullanici talebi):
  FPGA PDI'de artik echo yok; gercek stepgen + sanal encoder var:

    step_cmd (counts/s hiz komutu)
      -> DDS accumulator (F = sys_clk_freq)
      -> puls/dir uretimi (DIRSETUP / DIRHOLD / STEPLEN / STEPSPACE)
      -> sanal encoder (puls kenarlarini sayar)
      -> enc_count / step_pos_fb (counts, konum)

  Boylece step_pos_fb = gercek uretilen puls sayisi (konum) olur.

litexcnc referansi (kaynak olarak yararlanildi):
  ~/Masaüstü/litex/litex134/src/litexcnc/firmware/modules/stepgen.py
    - StepgenCounter : counter > 0 iken her clock 1 azalan sayac
    - DDS accumulator: position += speed - 0x4000_0000 (offset binary)
    - steplen / dir_hold / dir_setup sayaclari
    - hold_dds / wait : yon degisimi sirasinda DDS beklemede
  ~/Masaüstü/litex/litex134/src/litexcnc/firmware/modules/encoder.py
    - 3 kademeli gecikme (pin_A_delayed) ile kenar algilama
      (pin_A_delayed[1] & ~pin_A_delayed[2])

ONEMLI (LiteX verilog ureticisi): negatif sabitler `-26'd20000000` gibi
ISARETSIZ yazilir (litex/gen/fhdl/verilog.py:_generate_constant) ve
Verilog'da karsilastirma isaretsiz olur -> negatif yonde adim uretilmez.
Bu yuzden esikler ISARETLI SIGNAL olarak tutulur (F_pos / F_neg), negatif
literal kullanilmaz. (litexcnc de bu yuzden 0x4000_0000 offset kullanir.)

Zamanlama parametreleri (ns) build-time sabittir; varsayilanlar
ethercat.ini [JOINT_x] degerleriyle ayni:
  DIRSETUP=10000, DIRHOLD=10000, STEPLEN=5000, STEPSPACE=5000

Lisans: GPL-3.0
"""

from migen import *


class StepgenCounter(Module):
    """litexcnc StepgenCounter: counter > 0 iken her clock 1 azalir."""

    def __init__(self, size=16):
        self.counter = Signal(size)
        self.sync += If(
            self.counter > 0,
            self.counter.eq(self.counter - 1),
        )


class StepGenAxis(Module):
    """Tek eksen: hiz-modu stepgen + sanal (puls sayan) encoder.

    Girisler:
      step_cmd  : s32, counts/s (hiz komutu; + = ileri)
      enable    : bit, 0 ise accumulator sifirlanir ve puls uretilmez
      enc_reset : bit, 1 ise encoder sayaci sifirlanir

    Cikislar:
      step_pulse : bit, STEPLEN suresince 1 (puls)
      step_dir   : bit, 1 = + yon, 0 = - yon
      enc_count  : s32, sanal encoder sayaci (puls sayimi)
      pos_fb     : s32, = enc_count (step_pos_fb)
    """

    def __init__(self, sys_clk_freq=20e6,
                 dirsetup_ns=10000, dirhold_ns=10000,
                 steplen_ns=5000, stepspace_ns=5000):
        F = int(sys_clk_freq)
        dirsetup_cycles  = max(1, int(sys_clk_freq * dirsetup_ns / 1e9))
        dirhold_cycles   = max(1, int(sys_clk_freq * dirhold_ns / 1e9))
        steplen_cycles   = max(1, int(sys_clk_freq * steplen_ns / 1e9))
        stepspace_cycles = max(1, int(sys_clk_freq * stepspace_ns / 1e9))

        # --- Girisler ---
        self.step_cmd  = Signal((32, True))   # counts/s (hiz komutu)
        self.enable    = Signal()
        self.enc_reset = Signal()

        # --- Cikislar ---
        self.step_pulse = Signal()
        self.step_dir   = Signal()
        self.enc_count  = Signal((32, True))
        self.pos_fb     = Signal((32, True))

        # --- Isaretli esikler (negatif literal KULLANILMAZ, bkz. docstring) ---
        F_pos = Signal((32, True), reset=F)
        F_neg = Signal((32, True), reset=-F)

        # --- Hiz komutu clamp: +-F (F'den buyuk adim hizi mumkun degil) ---
        cmd_eff = Signal((32, True))
        self.comb += cmd_eff.eq(
            Mux(self.step_cmd > F_pos, F_pos,
                Mux(self.step_cmd < F_neg, F_neg, self.step_cmd))
        )

        # --- DDS accumulator (litexcnc: position += speed - 0x4000_0000) ---
        acc       = Signal((32, True))
        acc_add   = Signal((32, True))
        acc_next  = Signal((32, True))
        take_step = Signal()
        dir_want  = Signal()   # istenen yon: hiz komutunun isaret biti
        hold      = Signal()   # litexcnc hold_dds: yon degisimi beklemesi

        # --- litexcnc tarzi sayaclar (count-down) ---
        self.submodules.steplen_counter   = steplen_counter   = StepgenCounter(16)
        self.submodules.dirhold_counter   = dirhold_counter   = StepgenCounter(16)
        self.submodules.dirsetup_counter  = dirsetup_counter  = StepgenCounter(16)
        self.submodules.stepspace_counter = stepspace_counter = StepgenCounter(16)

        # step cikisi: steplen_counter > 0 iken 1 (litexcnc: step = counter > 0)
        self.comb += self.step_pulse.eq(steplen_counter.counter > 0)

        # --- DDS: acc += step_cmd; |acc| >= F -> 1 adim ---
        # Yon, hiz komutunun isaret bitinden gelir (litexcnc: speed[sign]).
        self.comb += [
            dir_want.eq(~cmd_eff[31]),
            acc_add.eq(acc + cmd_eff),
            acc_next.eq(acc_add),
            take_step.eq(0),
            If(acc_add >= F_pos,
                acc_next.eq(acc_add - F_pos),
                take_step.eq(1),
            ).Elif(acc_add <= F_neg,
                acc_next.eq(acc_add + F_pos),
                take_step.eq(1),
            ),
        ]

        # --- Zamanlama + yon (litexcnc hold_dds/wait mantigi) ---
        self.sync += [
            # DDS: enable ve bekleme yoksa ilerle; degilse sifirla
            If(self.enable & ~hold,
                acc.eq(acc_next),
            ).Else(
                acc.eq(0),
            ),
            # Yon degisimi: dirhold sayaci bitince dir guncellenir, ardindan
            # dirsetup suresi kadar adim uretilmez (hold).
            If(dir_want != self.step_dir,
                If(dirhold_counter.counter == 0,
                    self.step_dir.eq(dir_want),
                    dirsetup_counter.counter.eq(dirsetup_cycles),
                ),
            ),
            # hold: yon degisimi var veya dirsetup suresi dolmadi
            hold.eq((dir_want != self.step_dir) |
                    (dirsetup_counter.counter != 0)),
            # Adim tetigi: DDS esigi gecti, bekleme yok, stepspace doldu
            If(take_step & ~hold & (stepspace_counter.counter == 0),
                steplen_counter.counter.eq(steplen_cycles),
                dirhold_counter.counter.eq(steplen_cycles + dirhold_cycles),
                stepspace_counter.counter.eq(steplen_cycles + stepspace_cycles),
            ),
        ]

        # --- Sanal encoder: puls kenarlarini sayar ---
        # litexcnc encoder.py: 3 kademeli gecikme ile kenar algilama
        # (pin_A_delayed[1] & ~pin_A_delayed[2] = yukselen kenar)
        pulse_delayed = Signal(3)
        self.sync += [
            pulse_delayed.eq(Cat(self.step_pulse, pulse_delayed[:2])),
            If(self.enc_reset,
                self.enc_count.eq(0),
            ).Elif(pulse_delayed[1] & ~pulse_delayed[2],
                If(self.step_dir,
                    self.enc_count.eq(self.enc_count + 1),
                ).Else(
                    self.enc_count.eq(self.enc_count - 1),
                ),
            ),
        ]
        self.comb += self.pos_fb.eq(self.enc_count)


class RealEncoder(Module):
    """Gercek (A/B/Z) quadrature encoder - x4 mode (4 kenar/cevrim).

    2026-12-24 EKLEME (kullanici: "sanal ve real encoder A B Z okuma pinleri
    olacak"): FPGA'da artik SANAL encoder (StepGenAxis.enc_count, stepgen
    puls sayimi) YANINDA GERCEK encoder da var. Gercek encoder A/B/Z
    pinlerinden okunur (pinler ethercat_soc.py: ENC_PINS).

    litexcnc referansi:
      ~/Masaüstü/litex/litex134/src/litexcnc/firmware/modules/encoder.py
      create_quadrature_mode():
        count_ena = A_d[1] ^ A_d[2] ^ B_d[1] ^ B_d[2]
        count_dir = A_d[1] ^ B_d[2]
        if count_ena: count += count_dir ? +1 : -1
        Z yukselen kenar -> index_pulse; index_enable & Z_rise -> count=0
      3 kademeli gecikme (A_d, B_d, Z_d) = 2 FF senkronizer + kenar algilama
      (metastability onlemi: fpga4fun.com/QuadratureDecoder.html).

    Girisler:
      pin_A, pin_B, pin_Z : bit (ham pin; 2-FF senkronizer iceride)
      reset               : bit, 1 ise sayac 0
      index_en            : bit, 1 ise Z yukselen kenarinda sayac 0
    Cikislar:
      count      : s32, quadrature sayaci (x4)
      index_seen : bit, Z yukselen kenarinda 1 clock pulse
    """

    def __init__(self):
        self.pin_A = Signal()
        self.pin_B = Signal()
        self.pin_Z = Signal()
        self.reset = Signal()
        self.index_en = Signal()
        self.count = Signal((32, True))
        self.index_seen = Signal()

        # 3 kademeli gecikme: [0]=en yeni, [1]=1 clock once, [2]=2 clock once
        A_d = Signal(3)
        B_d = Signal(3)
        Z_d = Signal(3)
        count_ena = Signal()
        count_dir = Signal()

        # litexcnc: count_ena = A_d[1]^A_d[2]^B_d[1]^B_d[2]
        #           count_dir = A_d[1]^B_d[2]
        self.comb += [
            count_ena.eq(A_d[1] ^ A_d[2] ^ B_d[1] ^ B_d[2]),
            count_dir.eq(A_d[1] ^ B_d[2]),
        ]

        self.sync += [
            A_d.eq(Cat(self.pin_A, A_d[:2])),
            B_d.eq(Cat(self.pin_B, B_d[:2])),
            Z_d.eq(Cat(self.pin_Z, Z_d[:2])),
            # Z yukselen kenari -> index_seen (1 clock pulse)
            If(Z_d[1] & ~Z_d[2],
                self.index_seen.eq(1),
            ).Else(
                self.index_seen.eq(0),
            ),
            # reset veya (index_en & Z yukselen kenar) -> sayac 0
            If(self.reset | (self.index_en & Z_d[1] & ~Z_d[2]),
                self.count.eq(0),
            ).Elif(count_ena,
                If(count_dir,
                    self.count.eq(self.count + 1),
                ).Else(
                    self.count.eq(self.count - 1),
                ),
            ),
        ]
