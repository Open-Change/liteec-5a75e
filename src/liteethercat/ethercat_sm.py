#!/usr/bin/env python3
"""
ESC icin EtherCAT SyncManager (SM).

BELLEK MIMARISI (kritik):
  0x0000-0x0FFF (4KB)  — ESC Register'lari
  0x1000-0x1FFF (4KB)  — DPRAM Buffer 0 (master ve islemciye gorunur)
  0x2000-0x2FFF (4KB)  — Shadow Buffer 1 (dis dunyadan gizli)
  0x3000-0x3FFF (4KB)  — Shadow Buffer 2 (dis dunyadan gizli)
  ──────────────────────────────────────────────────────────────
  Toplam: 16KB BRAM, 14-bit adresleme

KRITIK DUZELTME V3:
- Sifir gecikmeli erisim icin kombinasyonel buffer rotasyon tahmini eklendi
  (islemci/ag shadow buffer'i yakalarken).
"""

from migen import *
from functools import reduce
from operator import or_

# ESC adres alani sabitleri
ESC_REGS_START   = 0x0000
ESC_REGS_END     = 0x0FFF
ESC_DPRAM_START  = 0x1000
ESC_DPRAM_END    = 0x1FFF
SHADOW_BUF1_BASE = 0x2000
SHADOW_BUF2_BASE = 0x3000
ESC_MEM_END      = 0x3FFF

ESC_MEM_BITS     = 14      # Tam adres alani 16KB


class EtherCATSyncManagerChannel(Module):
    """
    Tek bir SyncManager kanali.

    YAPILANDIRMA GEREKSINIMLERI:
    - phys_start_addr 0x1000-0x1FFF icinde olmali.
    - length 4KB'yi (buffer boyutu) asmamali.
    - phys_start_addr + length 0x2000'i asmamali.
    """
    def __init__(self, base_register_address, index=0):
        self.base_addr = base_register_address
        # 2026-12-17 DUZELTME (SM2/SM3 shadow buffer cakismasi):
        # Eski kod tum kanallar icin SHADOW_BUF1_BASE + offset kullaniyordu
        # (offset = addr - phys_start_addr). SM2 (0x1100) ve SM3 (0x1180)
        # icin offset ikisi de 0..63 -> AYNI 0x2000..0x203F alani!
        # Sonuc: master TxPDO okurken bazen RxPDO verisini okuyordu
        # (test_txpdo_dump: status=0x64, TxPDO=30..6f = RxPDO deseni).
        # COZUM: kanal basina ayri shadow alani (index * 0x400).
        #   index 0..3 -> shadow1: 0x2000/0x2400/0x2800/0x2C00
        #                 shadow2: 0x3000/0x3400/0x3800/0x3C00
        # 4 kanal x 2 buffer x 1024 byte = 8KB (0x2000-0x3FFF tam).
        self.index = index
        self.shadow1_base = SHADOW_BUF1_BASE + index * 0x400
        self.shadow2_base = SHADOW_BUF2_BASE + index * 0x400

        # ---------------------------------------------------------------------
        # Arayuzler
        # ---------------------------------------------------------------------
        # Ag tarafi (datagram parser)
        self.ecat_addr           = Signal(13)  # Datagram'dan gelen adres (0x0000-0x1FFF)
        # 2026-12-17 DUZELTME (PDI/PDO +2 byte kaymasi): LRW hem okuma hem yazma
        # oldugu icin okuma ve yazma adresleri FARKLI (read_byte_idx =
        # write_byte_idx + 2, BRAM okuma gecikmesi 2). Tek adres girisi ile
        # okuma strobu yazma adresini goruyordu -> ecat_access_first_byte /
        # ecat_will_capture_shadow yanlis hesaplaniyor ve okunan veri yanlis
        # buffer'dan geliyordu. COZUM: okuma adresi icin ayri giris.
        self.ecat_addr_rd        = Signal(13)  # OKUMA adresi (LRW/LRD)
        self.ecat_data_phase     = Signal()
        self.ecat_write_en       = Signal()
        self.ecat_read_en        = Signal()
        self.ecat_last_data_byte = Signal()

        # Islemci tarafi (PDI / Wishbone)
        self.proc_addr       = Signal(13)      # Islemciden gelen adres (0x0000-0x1FFF)
        self.proc_read_en    = Signal()
        self.proc_write_en   = Signal()
        self.proc_data_valid = Signal()
        self.proc_last_data_byte = Signal()  # <- yeni



        # Dual-port BRAM'e cikislar (14-bit, shadow buffer'lar dahil)
        self.ecat_bram_addr  = Signal(ESC_MEM_BITS)
        # 2026-12-17: OKUMA adresi icin ayri BRAM adresi (bkz. ecat_addr_rd)
        self.ecat_bram_addr_rd = Signal(ESC_MEM_BITS)
        self.proc_bram_addr  = Signal(ESC_MEM_BITS)

        # Teshis
        self.irq             = Signal()
        self.buffer_error    = Signal()

        # ---------------------------------------------------------------------
        # Yapilandirma register'lari
        # ---------------------------------------------------------------------
        self.phys_start_addr = Signal(13)
        self.length          = Signal(16)
        self.control         = Signal(8)
        self.status          = Signal(8)
        self.activate        = Signal()
        self.pdi_control     = Signal(8)

        # Yapilandirma bus'i
        #self.reg_write_addr  = Signal(16)
        #self.reg_write_data  = Signal(8)
        #self.reg_write_en    = Signal()
        #self.reg_read_addr   = Signal(16)
        #self.reg_read_data   = Signal(8)

        # ---- Register arayuzu: ag tarafi (ECAT) ----
        # 0x00-0x04, 0x06'ya sahip. Her seyi okur.
        self.ecat_reg_addr       = Signal(16)
        self.ecat_reg_write_data = Signal(8)
        self.ecat_reg_write_en   = Signal()
        self.ecat_reg_read_data  = Signal(8)

        # ---- Register arayuzu: islemci tarafi (PDI) ----
        # Sadece 0x07'ye sahip. Her seyi okur.
        self.pdi_reg_addr        = Signal(16)
        self.pdi_reg_write_data  = Signal(8)
        self.pdi_reg_write_en    = Signal()
        self.pdi_reg_read_data   = Signal(8)
        reconfig_write = Signal()
        # Teshis: baska bayta yazma denemesi
        self.reg_access_violation = Signal()

        self.ecat_sel = Signal()
        self.proc_sel = Signal()
        # ---------------------------------------------------------------------
        # Register adreslerinin cozulmesi
        # ---------------------------------------------------------------------
        ecat_reg_hit = Signal()
        pdi_reg_hit  = Signal()
        ecat_off     = Signal(3)
        pdi_off      = Signal(3)

        # ---------------------------------------------------------------------
        # 3-Buffer modu icin buffer isaretcileri
        # ---------------------------------------------------------------------
        sub_buffer_ecat   = Signal(2, reset=0)
        sub_buffer_proc   = Signal(2, reset=1)
        sub_buffer_shadow = Signal(2, reset=2)
        shadow_has_new_data = Signal()
        # 2026-12-17 TESHIS: sim'de pointer durumunu izlemek icin disa acildi
        self.sub_buffer_ecat = sub_buffer_ecat
        self.sub_buffer_proc = sub_buffer_proc
        self.sub_buffer_shadow = sub_buffer_shadow
        self.shadow_has_new_data = shadow_has_new_data

        # ---------------------------------------------------------------------
        # Mailbox durumu
        # ---------------------------------------------------------------------
        mailbox_buffer_locked = Signal()
        mailbox_irq_pending   = Signal()

        self.comb += [
            ecat_reg_hit.eq((self.ecat_reg_addr >= self.base_addr) &
                            (self.ecat_reg_addr <  self.base_addr + 8)),
            pdi_reg_hit.eq((self.pdi_reg_addr  >= self.base_addr) &
                           (self.pdi_reg_addr  <  self.base_addr + 8)),
            ecat_off.eq(self.ecat_reg_addr - self.base_addr),
            pdi_off.eq(self.pdi_reg_addr  - self.base_addr),
        ]

        # ---------------------------------------------------------------------
        # Yapilandirma yazma: ECAT 0x00-0x04, 0x06'ya sahip; PDI 0x07'ye sahip
        # ---------------------------------------------------------------------
        self.comb += reconfig_write.eq(
            self.ecat_reg_write_en & ecat_reg_hit & (ecat_off <= 0x04) & ~self.activate
        )

        self.sync += [
            self.reg_access_violation.eq(0),

            If(self.ecat_reg_write_en & ecat_reg_hit,
                Case(ecat_off, {
                    # 0x00-0x04: sadece SM devre disiyken, aksi halde sessizce yoksay
                    0x00: If(~self.activate, self.phys_start_addr[0:8].eq(self.ecat_reg_write_data)),
                    0x01: If(~self.activate, self.phys_start_addr[8:13].eq(self.ecat_reg_write_data[0:5])),
                    0x02: If(~self.activate, self.length[0:8].eq(self.ecat_reg_write_data)),
                    0x03: If(~self.activate, self.length[8:16].eq(self.ecat_reg_write_data)),
                    0x04: If(~self.activate, self.control.eq(self.ecat_reg_write_data)),
                    # 0x06 Activate: HER ZAMAN yazilabilir — tek yol bu
                    # kanali acmak/kapatmak
                    0x06: self.activate.eq(self.ecat_reg_write_data[0]),
                    "default": self.reg_access_violation.eq(1),
                })
            ),

            If(self.pdi_reg_write_en & pdi_reg_hit,
                If(pdi_off == 0x07,
                    # PDI Control — o da sadece SM devre disiyken (datasheet 2.11)
                    If(~self.activate, self.pdi_control.eq(self.pdi_reg_write_data))
                ).Else(
                    self.reg_access_violation.eq(1)
                )
            ),

            If(reconfig_write,
                sub_buffer_ecat.eq(0),
                sub_buffer_proc.eq(1),
                sub_buffer_shadow.eq(2),
                shadow_has_new_data.eq(0),
                self.status.eq(0),
                mailbox_buffer_locked.eq(0),
                mailbox_irq_pending.eq(0),
            ),
        ]
        activate_d = Signal()
        self.sync += activate_d.eq(self.activate)
        self.activated_now = Signal()    # strob: SM az once acildi
        self.comb += self.activated_now.eq(self.activate & ~activate_d)
        # ---------------------------------------------------------------------
        # Okuma: iki taraf da 8 baytin tamamini gorur
        # ---------------------------------------------------------------------
        def _reg_mux(off):
            return Array([
                self.phys_start_addr[0:8],
                Cat(self.phys_start_addr[8:13], Constant(0, 3)),
                self.length[0:8],
                self.length[8:16],
                self.control,
                self.status,
                self.activate,
                self.pdi_control,
            ])[off]

        self.comb += [
            If(ecat_reg_hit, self.ecat_reg_read_data.eq(_reg_mux(ecat_off))),
            If(pdi_reg_hit,  self.pdi_reg_read_data.eq(_reg_mux(pdi_off))),
        ]


        # ---------------------------------------------------------------------
        # Control'den modun cozulmesi
        # ---------------------------------------------------------------------
        is_mailbox_mode = Signal()
        direction_write = Signal()

        self.comb += [
            is_mailbox_mode.eq(self.control[0:2] == 0b10),
            direction_write.eq(self.control[2]),
        ]

        # ---------------------------------------------------------------------
        # Sinir kontrolu (kombinasyonel)
        # ---------------------------------------------------------------------
        buffer_end_addr = Signal(17)
        ecat_inside_buffer = Signal()
        proc_inside_buffer = Signal()

        self.comb += [
            buffer_end_addr.eq(self.phys_start_addr + self.length),

            self.buffer_error.eq(
                (self.phys_start_addr < ESC_DPRAM_START) |
                (buffer_end_addr > (ESC_DPRAM_END + 1)) |
                (self.length > 0x1000)
            ),

            ecat_inside_buffer.eq(
                (self.ecat_addr >= self.phys_start_addr) &
                (self.ecat_addr < buffer_end_addr) &
                (self.ecat_addr >= ESC_DPRAM_START)
            ),
            proc_inside_buffer.eq(
                (self.proc_addr >= self.phys_start_addr) &
                (self.proc_addr < buffer_end_addr) &
                (self.proc_addr >= ESC_DPRAM_START)
            ),
        ]

        ecat_window_last = Signal()
        self.comb += [
            ecat_window_last.eq(ecat_inside_buffer &
                                (self.ecat_addr == (buffer_end_addr - 1))),
            self.ecat_sel.eq(self.activate & ~self.buffer_error & ecat_inside_buffer),
            self.proc_sel.eq(self.activate & ~self.buffer_error & proc_inside_buffer),
        ]

        # ---------------------------------------------------------------------
        # 2026-12-17: OKUMA adresi (ecat_addr_rd) icin ayni sinir kontrolleri.
        # LRW'de okuma adresi yazma adresinden 2 byte onde oldugu icin ayri
        # hesaplanmalidir (aksi halde okuma yanlis SM kanalini/buffer'ini secer).
        # ---------------------------------------------------------------------
        ecat_inside_buffer_rd = Signal()
        ecat_window_last_rd   = Signal()
        self.ecat_sel_rd      = Signal()
        self.comb += [
            ecat_inside_buffer_rd.eq(
                (self.ecat_addr_rd >= self.phys_start_addr) &
                (self.ecat_addr_rd < buffer_end_addr) &
                (self.ecat_addr_rd >= ESC_DPRAM_START)
            ),
            ecat_window_last_rd.eq(ecat_inside_buffer_rd &
                                   (self.ecat_addr_rd == (buffer_end_addr - 1))),
            self.ecat_sel_rd.eq(self.activate & ~self.buffer_error &
                                ecat_inside_buffer_rd),
        ]

        # ---------------------------------------------------------------------
        # Buffer rotasyon FSM'i
        # ---------------------------------------------------------------------
        proc_access_first_byte = Signal()
        ecat_access_first_byte = Signal()
        ecat_access_first_byte_rd = Signal()

        self.comb += [
            proc_access_first_byte.eq(
                proc_inside_buffer & (self.proc_addr == self.phys_start_addr)
            ),
            ecat_access_first_byte.eq(
                ecat_inside_buffer & (self.ecat_addr == self.phys_start_addr)
            ),
            # 2026-12-17: okuma tarafi OKUMA adresini kullanir
            ecat_access_first_byte_rd.eq(
                ecat_inside_buffer_rd & (self.ecat_addr_rd == self.phys_start_addr)
            ),
        ]

        # ---------------------------------------------------------------------
        # 2026-12-17 DUZELTME (SM3 3-buffer rotasyon yarisi):
        # PDI 64 byte'i 19.2 us'de yaziyor (~52 kHz), master 1 kHz'de okuyor.
        # PDI master'dan ~50 kat hizli oldugu icin rotasyonlar birikiyor ve
        # PDI master'in OKUDUGU buffer'a yazabiliyor -> TxPDO karisik
        # (status 0x1B yerine 0x00 okunuyor; 20 okumada 8 kez).
        # COZUM (gercek EtherCAT "buffer full" davranisi):
        #   ecat_read_active : master okumasi boyunca 1 (ilk byte -> son byte)
        #   pdi_busy         : status[1] (okunmamis veri) | ecat_read_active
        # PDI, pdi_busy=1 iken yeni tur baslatmaz -> cakisma olmaz.
        # ---------------------------------------------------------------------
        ecat_read_active = Signal()
        self.ecat_read_active = ecat_read_active
        self.pdi_busy = Signal()
        self.sync += [
            If(self.ecat_read_en & ecat_access_first_byte_rd,
                ecat_read_active.eq(1)
            ),
            If(self.ecat_read_en & (ecat_window_last_rd | self.ecat_last_data_byte),
                ecat_read_active.eq(0)
            ),
        ]
        self.comb += self.pdi_busy.eq(self.status[1] | ecat_read_active)

        self.sync += [
            If(self.activate & ~self.buffer_error,
                If(is_mailbox_mode,
                    # ========================== MAILBOX MODE ==========================
                    If(direction_write,
                        If(self.ecat_write_en & ecat_inside_buffer & (self.ecat_last_data_byte | ecat_window_last),
                            mailbox_buffer_locked.eq(1),
                            self.status[0].eq(1),
                            If(self.pdi_control[0], mailbox_irq_pending.eq(1))
                        ),
                        If(self.pdi_control[0] & mailbox_buffer_locked,
                            mailbox_buffer_locked.eq(0),
                            self.status[0].eq(0),
                            mailbox_irq_pending.eq(0)
                        )
                    ).Else(
                        # Mailbox TX: DUZELTILDI — yazma bitince tetikle
                        If(self.proc_write_en & proc_inside_buffer &
                           self.proc_data_valid & self.proc_last_data_byte,
                            mailbox_buffer_locked.eq(1),
                            self.status[3].eq(1),
                            If(self.pdi_control[3], mailbox_irq_pending.eq(1))
                        ),
                        If(self.ecat_read_en & ecat_inside_buffer_rd & (self.ecat_last_data_byte | ecat_window_last_rd),
                            mailbox_buffer_locked.eq(0),
                            self.status[3].eq(0),
                            mailbox_irq_pending.eq(0)
                        )
                    ),
                    self.irq.eq(mailbox_irq_pending)

                ).Else(
                    # ========================== 3-BUFFER MODE ==========================
                    If(direction_write,
                        # RxPDO: ag yazar, islemci okur (degismedi)
                        If(self.ecat_write_en & ecat_inside_buffer & (self.ecat_last_data_byte | ecat_window_last),
                            sub_buffer_ecat.eq(sub_buffer_shadow),
                            sub_buffer_shadow.eq(sub_buffer_ecat),
                            shadow_has_new_data.eq(1),
                            self.status[0].eq(1),
                            self.status[2:4].eq(sub_buffer_ecat)
                        ),

                        If(self.proc_read_en & proc_access_first_byte,
                            If(shadow_has_new_data,
                                sub_buffer_proc.eq(sub_buffer_shadow),
                                sub_buffer_shadow.eq(sub_buffer_proc),
                                shadow_has_new_data.eq(0),
                                self.status[0].eq(0)
                            )
                        )
                    ).Else(
                        # TxPDO: islemci yazar, ag okur
                        # DUZELTILDI: rotasyon sadece yazma bitince
                        If(self.proc_write_en & proc_inside_buffer &
                           self.proc_data_valid & self.proc_last_data_byte,
                            sub_buffer_proc.eq(sub_buffer_shadow),
                            sub_buffer_shadow.eq(sub_buffer_proc),
                            shadow_has_new_data.eq(1),
                            self.status[1].eq(1)
                        ),

                        If(self.ecat_read_en & ecat_access_first_byte_rd,
                            If(shadow_has_new_data,
                                sub_buffer_ecat.eq(sub_buffer_shadow),
                                sub_buffer_shadow.eq(sub_buffer_ecat),
                                shadow_has_new_data.eq(0),
                                self.status[1].eq(0)
                            )
                        )
                    ),

                    self.irq.eq(shadow_has_new_data & self.pdi_control[0])
                )
            ).Else(
                mailbox_buffer_locked.eq(0),
                mailbox_irq_pending.eq(0),
                sub_buffer_ecat.eq(0),
                sub_buffer_proc.eq(1),
                sub_buffer_shadow.eq(2),
                shadow_has_new_data.eq(0),
                self.status.eq(0),
                self.irq.eq(0)
            )
        ]

        # ---------------------------------------------------------------------
        # BRAM'e adres cevirisi (rotasyon tahminli kombinasyonel)
        # ---------------------------------------------------------------------
        ecat_offset = Signal(16)
        proc_offset = Signal(16)
        # 2026-12-17: OKUMA adresi icin ayri offset / buffer secimi
        ecat_offset_rd = Signal(16)
        ecat_will_capture_shadow_rd = Signal()
        ecat_effective_buffer_rd = Signal(2)

        # Sifir gecikme icin rotasyon tahmini
        proc_will_capture_shadow = Signal()
        ecat_will_capture_shadow = Signal()
        proc_effective_buffer = Signal(2)
        ecat_effective_buffer = Signal(2)

        self.comb += [
            ecat_offset.eq(self.ecat_addr - self.phys_start_addr),
            proc_offset.eq(self.proc_addr - self.phys_start_addr),
            ecat_offset_rd.eq(self.ecat_addr_rd - self.phys_start_addr),

            # Kombinasyonel tahmin: islemci ilk bayti okursa
            # ve yeni veri varsa, onu HEMEN shadow'a yonlendir
            proc_will_capture_shadow.eq(
                self.proc_read_en & proc_access_first_byte &
                shadow_has_new_data & ~is_mailbox_mode & direction_write
            ),

            ecat_will_capture_shadow.eq(
                self.ecat_read_en & ecat_access_first_byte &
                shadow_has_new_data & ~is_mailbox_mode & ~direction_write
            ),

            # 2026-12-17: okuma tarafi OKUMA adresinin ilk baytina bakar
            ecat_will_capture_shadow_rd.eq(
                self.ecat_read_en & ecat_access_first_byte_rd &
                shadow_has_new_data & ~is_mailbox_mode & ~direction_write
            ),

            proc_effective_buffer.eq(
                Mux(proc_will_capture_shadow, sub_buffer_shadow, sub_buffer_proc)
            ),

            ecat_effective_buffer.eq(
                Mux(ecat_will_capture_shadow, sub_buffer_shadow, sub_buffer_ecat)
            ),

            ecat_effective_buffer_rd.eq(
                Mux(ecat_will_capture_shadow_rd, sub_buffer_shadow, sub_buffer_ecat)
            ),
        ]

        # Ag tarafinin yonlendirilmesi
        self.comb += [
            If(is_mailbox_mode,
                self.ecat_bram_addr.eq(self.ecat_addr)
            ).Else(
                If(ecat_effective_buffer == 0,
                    self.ecat_bram_addr.eq(self.phys_start_addr + ecat_offset)
                ).Elif(ecat_effective_buffer == 1,
                    self.ecat_bram_addr.eq(self.shadow1_base + ecat_offset)
                ).Else(
                    self.ecat_bram_addr.eq(self.shadow2_base + ecat_offset)
                )
            )
        ]

        # 2026-12-17: Ag OKUMA tarafinin yonlendirilmesi (ecat_addr_rd)
        self.comb += [
            If(is_mailbox_mode,
                self.ecat_bram_addr_rd.eq(self.ecat_addr_rd)
            ).Else(
                If(ecat_effective_buffer_rd == 0,
                    self.ecat_bram_addr_rd.eq(self.phys_start_addr + ecat_offset_rd)
                ).Elif(ecat_effective_buffer_rd == 1,
                    self.ecat_bram_addr_rd.eq(self.shadow1_base + ecat_offset_rd)
                ).Else(
                    self.ecat_bram_addr_rd.eq(self.shadow2_base + ecat_offset_rd)
                )
            )
        ]

        # Islemci tarafinin yonlendirilmesi
        self.comb += [
            If(is_mailbox_mode,
                self.proc_bram_addr.eq(self.proc_addr)
            ).Else(
                If(proc_effective_buffer == 0,
                    self.proc_bram_addr.eq(self.phys_start_addr + proc_offset)
                ).Elif(proc_effective_buffer == 1,
                    self.proc_bram_addr.eq(self.shadow1_base + proc_offset)
                ).Else(
                    self.proc_bram_addr.eq(self.shadow2_base + proc_offset)
                )
            )
        ]


class EtherCATSyncManagerManager(Module):
    """SyncManager yoneticisi."""
    def __init__(self, start_addr=0x0800, size=0x0008, count=4):
        if count < 4:
            raise ValueError(f"SyncManager sayisi < 4 olamaz")
        if start_addr + size * count > 0x1000:
            raise ValueError(f"Register'lar 0x0FFF'i asiyor")

        self.start_addr = start_addr
        self.size = size
        self.count = count

        self.ecat_addr           = Signal(13)
        # 2026-12-17: OKUMA adresi (LRW'de yazma adresinden 2 byte onde)
        self.ecat_addr_rd        = Signal(13)
        self.ecat_data_phase     = Signal()
        self.ecat_write_en       = Signal()
        self.ecat_read_en        = Signal()
        self.ecat_last_data_byte = Signal()

        self.proc_addr       = Signal(13)
        self.proc_read_en    = Signal()
        self.proc_write_en   = Signal()
        self.proc_data_valid = Signal()
        self.proc_last_data_byte = Signal()

        # Ag tarafindan bus (EtherCAT master)
        self.ecat_reg_addr       = Signal(16)
        self.ecat_reg_write_data = Signal(8)
        self.ecat_reg_write_en   = Signal()
        self.ecat_reg_read_data  = Signal(8)

        # Islemci tarafindan bus (PDI)
        self.pdi_reg_addr        = Signal(16)
        self.pdi_reg_write_data  = Signal(8)
        self.pdi_reg_write_en    = Signal()
        self.pdi_reg_read_data   = Signal(8)

        # Toplanmis cikislar
        self.reg_access_violation = Signal()
        self.irq_out              = Signal()


        self.channels = []
        irq_signals = []

        read_data_ecat = []
        read_data_pdi  = []
        violations     = []

        for idx in range(self.count):
            sm_base_addr = self.start_addr + (idx * self.size)
            # 2026-12-17: index -> kanal basina ayri shadow buffer alani
            ch = EtherCATSyncManagerChannel(base_register_address=sm_base_addr,
                                            index=idx)
            self.channels.append(ch)
            self.submodules += ch

            self.comb += [
                ch.ecat_addr.eq(self.ecat_addr),
                ch.ecat_addr_rd.eq(self.ecat_addr_rd),
                ch.ecat_data_phase.eq(self.ecat_data_phase),
                ch.ecat_write_en.eq(self.ecat_write_en),
                ch.ecat_read_en.eq(self.ecat_read_en),
                ch.ecat_last_data_byte.eq(self.ecat_last_data_byte),

                ch.proc_addr.eq(self.proc_addr),
                ch.proc_read_en.eq(self.proc_read_en),
                ch.proc_write_en.eq(self.proc_write_en),
                ch.proc_data_valid.eq(self.proc_data_valid),
                ch.proc_last_data_byte.eq(self.proc_last_data_byte),

                ch.ecat_reg_addr.eq(self.ecat_reg_addr),
                ch.ecat_reg_write_data.eq(self.ecat_reg_write_data),
                ch.ecat_reg_write_en.eq(self.ecat_reg_write_en),

                ch.pdi_reg_addr.eq(self.pdi_reg_addr),
                ch.pdi_reg_write_data.eq(self.pdi_reg_write_data),
                ch.pdi_reg_write_en.eq(self.pdi_reg_write_en),
            ]

            read_data_ecat.append(ch.ecat_reg_read_data)
            read_data_pdi.append(ch.pdi_reg_read_data)
            violations.append(ch.reg_access_violation)
            irq_signals.append(ch.irq)

            # Toplama (pencere disindaki her kanal 0 verir)
            self.comb += [
                self.ecat_reg_read_data.eq(reduce(or_, read_data_ecat)),
                self.pdi_reg_read_data.eq(reduce(or_, read_data_pdi)),
                self.reg_access_violation.eq(reduce(or_, violations)),
                self.irq_out.eq(reduce(or_, irq_signals)),
            ]

        self.any_ecat_sel = Signal()
        self.final_ecat_bram_addr = Signal(ESC_MEM_BITS)
        # 2026-12-17: OKUMA adresi icin ayri arbitrasyon cikislari
        self.any_ecat_sel_rd = Signal()
        self.final_ecat_bram_addr_rd = Signal(ESC_MEM_BITS)
        self.any_proc_sel = Signal()
        self.final_proc_bram_addr = Signal(ESC_MEM_BITS)

        arb = If(self.channels[0].ecat_sel,
            self.any_ecat_sel.eq(1),
            self.final_ecat_bram_addr.eq(self.channels[0].ecat_bram_addr))
        for ch in self.channels[1:]:
            arb = arb.Elif(ch.ecat_sel,
                self.any_ecat_sel.eq(1),
                self.final_ecat_bram_addr.eq(ch.ecat_bram_addr))

        arb_rd = If(self.channels[0].ecat_sel_rd,
            self.any_ecat_sel_rd.eq(1),
            self.final_ecat_bram_addr_rd.eq(self.channels[0].ecat_bram_addr_rd))
        for ch in self.channels[1:]:
            arb_rd = arb_rd.Elif(ch.ecat_sel_rd,
                self.any_ecat_sel_rd.eq(1),
                self.final_ecat_bram_addr_rd.eq(ch.ecat_bram_addr_rd))
        arb2 = If(self.channels[0].proc_sel,
            self.any_proc_sel.eq(1),
            self.final_proc_bram_addr.eq(self.channels[0].proc_bram_addr))
        for ch in self.channels[1:]:
            arb2 = arb2.Elif(ch.proc_sel,
                self.any_proc_sel.eq(1),
                self.final_proc_bram_addr.eq(ch.proc_bram_addr))

        self.comb += arb
        self.comb += arb_rd
        self.comb += arb2


