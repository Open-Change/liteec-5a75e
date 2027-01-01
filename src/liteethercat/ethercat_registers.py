#!/usr/bin/env python3
"""
ESC Register File — EtherCAT Slave Controller'in temel kontrol register'lari.

0x0000-0x0FFF adres alanini kapsar, sunlar HARIC:
  - 0x0600-0x067F (FMMU) — EtherCATFMMUManager tarafindan islenir
  - 0x0800-0x081F (SM)   — EtherCATSyncManagerManager tarafindan islenir
  - 0x1000+       (DPRAM) — BRAM

Uygulanan register'lar (ETG.1000.4 Section 6):
  0x0000-0x0001  Type (salt-okunur, cip kimligi)
  0x0002         Revision (salt-okunur)
  0x0003         Build (salt-okunur)
  0x0010-0x0011  Configured Station Address (Station Alias 0x0012-0x0013 henuz uygulanmadi)
  0x0120-0x0121  AL Control (master durum degistirme komutunu yazar)
  0x0130-0x0131  AL Status (slave mevcut durumu bildirir)
  0x0134-0x0135  AL Status Code (gecis basarisiz olursa hata kodu)
  0x0200-0x0203  IRQ Mask (simdilik salt-okunur 0)
  0x0300-0x030F  RX Error Counters (Port 0-3, simdilik salt-okunur 0)
  0x0910-0x0917  DC System Time (Distributed Clocks, simdilik salt-okunur 0)
  0x0981         DC Activation (SYNC0/1, simdilik salt-okunur 0)

Uygulanmadi (gelecek):
  - DL Status/Control (0x0110+)
  - SII EEPROM Interface (0x0500+)
  - Tam AL durum makinesi (simdilik Init'te tutuluyor)
  - DC Time Offset/Delay (0x0920+)
"""

from migen import *

from ethercat_al import ALStateMachine





class ESCRegisterFile(Module):
    """Core ESC registers."""

    # Kimlik sabitleri (ETG.1000.4 Table 6-9)
    # ESC Type 0x0000: 0x01=ET1100, 0x02=ET1200, 0x04=FPGA, 0x05=LAN9252
    ESC_TYPE     = 0x04   # FPGA (custom ESC)
    ESC_REVISION = 0x01
    ESC_BUILD    = 0xDEAD

    # AL State codes
    AL_STATE_INIT    = 0x0001
    AL_STATE_PREOP   = 0x0002
    AL_STATE_SAFEOP  = 0x0004
    AL_STATE_OP      = 0x0008

    # 0x0006: DPRAM boyutu (KB). Master'a gorunen 4KB.
    RAM_SIZE_KB = 4
    # 0x0007: Port descriptor. Bit0=Port0, Bit1=Port1.
    # liteethercat 2 fiziksel porta sahip -> 0b00000011 = 0x03
    # (ONCEKI DEGER 0b00001111 = 4 port idi, YANLIS)
    PORT_DESC = 0b00000011
    # 0x0008-0x0009: Features. DC yok -> 0x0000
    ESC_FEATURES = 0x0000

    def __init__(self,fmmu_start=0x0600, fmmu_count=4, sm_start=0x0800, sm_count=4):
        # ---------------------------------------------------------------------
        # ESCMemory arayuzu
        # ---------------------------------------------------------------------
        self.address_read  = Signal(13)
        self.data_read     = Signal(8)
        self.hit           = Signal()  # adres islenen pencereye duser
        self.address_write = Signal(13)
        self.data_write    = Signal(8)
        self.write_en      = Signal()

        # ---------------------------------------------------------------------
        # Register'lar (senkron)
        # ---------------------------------------------------------------------
        # 0x0010-0x0011: Configured Station Address
        self.station_address = Signal(16, reset=0x0000)
        self.reg_write_prot = Signal(8, reset=0x00)
        self.rw_offset = Signal(16, reset=0x0000)
        self.al_event_request = Signal(8, reset=0x00)
        self.lost_link_cnt = Array([Signal(8) for _ in range(4)])

        self.station_alias = Signal(16, reset=0x0000)
        self.station_alias_out = Signal(16)
        self.alias_enable_out  = Signal()
        # 0x0100-0x0103: DL Control/Status
        self.dl_control = Signal(32, reset=0x00000000)

        self.link0_up    = Signal(reset=0)   # reset=0: link kanitlanir, varsayilmaz
        self.link1_up    = Signal(reset=0)
        self.loop0_closed = Signal()
        self.loop1_closed = Signal()

        self.sm0_activated = Signal()
        self.sm1_activated = Signal()

        self.dl_status = Signal(16)

        # 0x0120-0x0121: AL Control (master'dan istek)
        self.al_control = Signal(16, reset=self.AL_STATE_INIT)

        # 0x0130-0x0131: AL Status (mevcut durum)
        self.al_status = Signal(16, reset=self.AL_STATE_INIT)

        # 0x0134-0x0135: AL Status Code (hata kodu)
        self.al_status_code = Signal(16, reset=0x0000)

        self.submodules.al_fsm = al_fsm = ALStateMachine()

        # ------------------------------------------------------------------
        # AL Control yazma strobe'i (SOES uyumlu)
        # ------------------------------------------------------------------
        # ONEMLI: Eski kod sayac bit0 kenarini kullaniyordu ve her 2. yazmada
        # bir tetikleniyordu (bug). Simdi dogrudan write_en & adres kullanilir.
        al_control_write_strobe = Signal()
        self.comb += al_control_write_strobe.eq(
            self.write_en & (self.address_write == 0x0120)
        )
        # 2026-12-10 KRITIK DUZELTME: strobe write ile AYNI cycle'da tetiklenince
        # al_fsm.al_control_value O eski al_control'u okuyordu (write henuz commit
        # olmamis) -> FSM eski state'i (INIT) goruyordu, PREOP'u degil -> PREOP
        # timeout. Strobe'u 1 cycle geciktir -> al_control commit olmus olur.
        al_control_write_strobe_d = Signal()
        self.sync += al_control_write_strobe_d.eq(al_control_write_strobe)

        # ------------------------------------------------------------------
        # SM yapilandirma / aktivasyon durumu (SM manager'dan gelir)
        # ------------------------------------------------------------------
        # sm0_activated / sm1_activated zaten disaridan baglaniyor.
        # sm2/sm3 ve "configured" sinyalleri de disaridan baglanacak.
        self.sm2_activated = Signal()
        self.sm3_activated = Signal()
        self.sm0_configured = Signal()
        self.sm1_configured = Signal()
        self.sm2_configured = Signal()
        self.sm3_configured = Signal()

        self.comb += [
            al_fsm.al_control_write.eq(al_control_write_strobe_d),
            al_fsm.al_control_value.eq(self.al_control),
            # SM0/SM1 (mailbox) - PREOP icin
            al_fsm.sm0_activated.eq(self.sm0_activated),
            al_fsm.sm1_activated.eq(self.sm1_activated),
            al_fsm.sm0_configured.eq(self.sm0_configured),
            al_fsm.sm1_configured.eq(self.sm1_configured),
            # SM2/SM3 (process data) - SAFEOP/OP icin
            al_fsm.sm2_activated.eq(self.sm2_activated),
            al_fsm.sm3_activated.eq(self.sm3_activated),
            al_fsm.sm2_configured.eq(self.sm2_configured),
            al_fsm.sm3_configured.eq(self.sm3_configured),
        ]

        # AL FSM cikislari (SM manager'a: inputs/outputs enable)
        self.inputs_enable  = al_fsm.inputs_enable
        self.outputs_enable = al_fsm.outputs_enable

        self.sync += [
            self.al_status.eq(al_fsm.al_status),
            self.al_status_code.eq(al_fsm.al_status_code),
        ]

        # ---------------------------------------------------------------------
        # PU'ya aktarim
        # ---------------------------------------------------------------------
        self.fp_address_out = Signal(16)
        #self.comb += self.fp_address_out.eq(self.station_address)
        #self.dl_reset_position = Signal()  # position counter reset darbesi
        self.comb += [
            # DL Status (ETG.1000.4 Table 8)
            # Bit 0: PDI operational / EEPROM loaded
            self.dl_status[0].eq(1),
            # Bit 4/5: Port 0/1 Link
            self.dl_status[4].eq(self.link0_up),
            self.dl_status[5].eq(self.link1_up),
            # Bit 8/9: Port 0/1 Loop (ONCEKI KOD HATALIYDI: bit9=link0, bit11=link1)
            self.dl_status[8].eq(self.loop0_closed),
            self.dl_status[9].eq(self.loop1_closed),
            # Bit 12/13: Port 0/1 Communication
            self.dl_status[12].eq(self.link0_up),
            self.dl_status[13].eq(self.link1_up),
        ]

        # ---------------------------------------------------------------------
        # Teshis
        # ---------------------------------------------------------------------

        self.station_addr_write_count = Signal(32)

        # ---------------------------------------------------------------------
        # 2026-12-17 TESHIS: disaridan surulen debug register'lari (0x0F00-0x0F0B)
        # FcsReplacer'in crc.value / fcs_val / sayaclarini BRD ile okumak icin.
        # ---------------------------------------------------------------------
        self.dbg_crc    = Signal(32)
        self.dbg_fcs    = Signal(32)
        self.dbg_frames = Signal(16)
        self.dbg_bytes  = Signal(16)
        self.dbg_in     = Signal(16)
        self.dbg_out    = Signal(16)
        self.dbg_esc_in  = Signal(16)
        self.dbg_esc_out = Signal(16)
        self.dbg_cap     = [Signal(8) for _ in range(16)]

        # ---------------------------------------------------------------------
        # Yazma (senkron)
        # ---------------------------------------------------------------------
        self.sync += [
            If(self.write_en,
                # 0x0010-0x0011: Station Address (little-endian)
                If(self.address_write == 0x0010,
                    self.station_address[0:8].eq(self.data_write),
                    self.station_addr_write_count.eq(self.station_addr_write_count + 1),
                ),
                If(self.address_write == 0x0011,
                    self.station_address[8:16].eq(self.data_write),
                ),

                If(self.address_write == 0x0100,
                    self.dl_control[0:8].eq(self.data_write),
                ),
                If(self.address_write == 0x0101,
                    self.dl_control[8:16].eq(self.data_write),
                ),
                If(self.address_write == 0x0102,
                    self.dl_control[16:24].eq(self.data_write),
                ),
                If(self.address_write == 0x0103,
                    self.dl_control[24:32].eq(self.data_write),
                ),

                # 0x0120-0x0121: AL Control
                If(self.address_write == 0x0120,
                    self.al_control[0:8].eq(self.data_write),
                ),
                If(self.address_write == 0x0121,
                    self.al_control[8:16].eq(self.data_write),
                ),

                # 0x0134-0x0135: AL Status Code (master temizleyebilir)
                If(self.address_write == 0x0134,
                    self.al_status_code[0:8].eq(self.data_write),
                ),
                If(self.address_write == 0x0135,
                    self.al_status_code[8:16].eq(self.data_write),
                ),
            )
        ]

        # ---------------------------------------------------------------------
        # En basit AL State Machine: simdilik Init'te tut, komutlari yoksay
        # ---------------------------------------------------------------------
        # Gelecekte burada tam FSM Init->PreOP->SafeOP->OP, FMMU/SM
        # yapilandirmasi kontrolu ve hatalarda al_status_code ayari olacak.
        # Simdilik: her zaman Init, datagram testini bloklamamak icin.
        #self.sync += [
        #    self.al_status.eq(self.AL_STATE_INIT),
        #]

        self.comb += [
            self.station_alias_out.eq(self.station_alias),
            self.alias_enable_out.eq(self.dl_control[24]),
        ]

        # ---------------------------------------------------------------------
        # Okuma (kombinasyonel)
        # ---------------------------------------------------------------------
        # Adresin islenen pencerelere dusup dusmedigini belirle
        read_data_comb = Signal(8)

        #self.comb += [
        #    self.hit.eq(
        #        # 0x0000-0x0003: Type/Revision/Build
        #        (self.address_read <= 0x000a) |
        #        # 0x0010-0x0013: Station Address (+ Alias, henuz uygulanmadi)
        #        ((self.address_read >= 0x0010) & (self.address_read <= 0x0013)) |
        #        # 0x0100-0x0103: DL Control (EKLEINDI)
        #        ((self.address_read >= 0x0100) & (self.address_read <= 0x0103)) |
        #        # 0x0120-0x0135: AL Control/Status/Code
        #        ((self.address_read >= 0x0120) & (self.address_read <= 0x0135)) |
        #        # 0x0200-0x0203: IRQ Mask
        #        ((self.address_read >= 0x0200) & (self.address_read <= 0x0203)) |
        #        # 0x0300-0x030F: RX Error Counters (4 port x 4 sayac)
        #        ((self.address_read >= 0x0300) & (self.address_read <= 0x030F)) |
        #        # 0x0910-0x0917: DC System Time
        #        ((self.address_read >= 0x0910) & (self.address_read <= 0x0917)) |
        #        # 0x0981: DC Activation
        #        (self.address_read == 0x0981)
        #    ),
        #]

        # Okuma mux'i (kombinasyonel icin Case, If zincirinden hizli)
        self.comb += [
                # ONEMLI: hit.eq(1) Case'den once gelmeli — yoksa "default" onu ezmez.
                self.hit.eq(1),
            #If(self.hit,
                Case(self.address_read, {
                    # 0x0000-0x0003: Type/Revision/Build (read-only)
                    0x0000: read_data_comb.eq(self.ESC_TYPE),
                    0x0001: read_data_comb.eq(self.ESC_REVISION),
                    0x0002: read_data_comb.eq(self.ESC_BUILD & 0xFF),
                    0x0003: read_data_comb.eq(self.ESC_BUILD >> 8),
                    0x0004: read_data_comb.eq(fmmu_count),
                    0x0005: read_data_comb.eq(sm_count),
                    0x0006: read_data_comb.eq(self.RAM_SIZE_KB),
                    0x0007: read_data_comb.eq(self.PORT_DESC),
                    0x0008: read_data_comb.eq(self.ESC_FEATURES & 0xFF),
                    0x0009: read_data_comb.eq(self.ESC_FEATURES >> 8),
                    # 0x0010-0x0011: Station Address
                    0x0010: read_data_comb.eq(self.station_address[0:8]),
                    0x0011: read_data_comb.eq(self.station_address[8:16]),

                    # 0x0012-0x0013: Station Alias
                    0x0012: read_data_comb.eq(self.station_alias[0:8]),
                    0x0013: read_data_comb.eq(self.station_alias[8:16]),

                    0x0020: read_data_comb.eq(self.reg_write_prot),   # enable shadow=0
                    0x0021: read_data_comb.eq(self.reg_write_prot),

                    0x0100: read_data_comb.eq(self.dl_control[0:8]),
                    0x0101: read_data_comb.eq(self.dl_control[8:16]),
                    0x0102: read_data_comb.eq(self.dl_control[16:24]),
                    0x0103: read_data_comb.eq(self.dl_control[24:32]),
                    0x0108: read_data_comb.eq(self.rw_offset[0:8]),
                    0x0109: read_data_comb.eq(self.rw_offset[8:16]),

                    # 0x0110-0x0111: DL status
                    0x0110: read_data_comb.eq(self.dl_status[0:8]),
                    0x0111: read_data_comb.eq(self.dl_status[8:16]),
                    # 0x0120-0x0121: AL Control
                    0x0120: read_data_comb.eq(self.al_control[0:8]),
                    0x0121: read_data_comb.eq(self.al_control[8:16]),

                    # 0x0130-0x0131: AL Status
                    0x0130: read_data_comb.eq(self.al_status[0:8]),
                    0x0131: read_data_comb.eq(self.al_status[8:16]),

                    # 0x0134-0x0135: AL Status Code
                    0x0134: read_data_comb.eq(self.al_status_code[0:8]),
                    0x0135: read_data_comb.eq(self.al_status_code[8:16]),

                    0x0220: read_data_comb.eq(self.al_event_request),
                    0x0310: read_data_comb.eq(self.lost_link_cnt[0]),
                    0x0311: read_data_comb.eq(self.lost_link_cnt[1]),
                    0x0312: read_data_comb.eq(self.lost_link_cnt[2]),
                    0x0313: read_data_comb.eq(self.lost_link_cnt[3]),

                    # 2026-12-17 TESHIS: FcsReplacer debug register'lari
                    # 0x0F00-0x0F03: crc.value (sink.last aninda)
                    0x0F00: read_data_comb.eq(self.dbg_crc[0:8]),
                    0x0F01: read_data_comb.eq(self.dbg_crc[8:16]),
                    0x0F02: read_data_comb.eq(self.dbg_crc[16:24]),
                    0x0F03: read_data_comb.eq(self.dbg_crc[24:32]),
                    # 0x0F04-0x0F07: fcs_val[0..3] (CRC_OUT'ta cikacak byte'lar)
                    0x0F04: read_data_comb.eq(self.dbg_fcs[0:8]),
                    0x0F05: read_data_comb.eq(self.dbg_fcs[8:16]),
                    0x0F06: read_data_comb.eq(self.dbg_fcs[16:24]),
                    0x0F07: read_data_comb.eq(self.dbg_fcs[24:32]),
                    # 0x0F08-0x0F09: islenen frame sayisi
                    0x0F08: read_data_comb.eq(self.dbg_frames[0:8]),
                    0x0F09: read_data_comb.eq(self.dbg_frames[8:16]),
                    # 0x0F0A-0x0F0B: RUN'da cikan byte sayisi
                    0x0F0A: read_data_comb.eq(self.dbg_bytes[0:8]),
                    0x0F0B: read_data_comb.eq(self.dbg_bytes[8:16]),
                    # 0x0F0C-0x0F0D: FcsReplacer sink'ten alinan toplam byte
                    0x0F0C: read_data_comb.eq(self.dbg_in[0:8]),
                    0x0F0D: read_data_comb.eq(self.dbg_in[8:16]),
                    # 0x0F0E-0x0F0F: FcsReplacer source'a verilen toplam byte
                    0x0F0E: read_data_comb.eq(self.dbg_out[0:8]),
                    0x0F0F: read_data_comb.eq(self.dbg_out[8:16]),
                    # 0x0F10-0x0F11: ESC giris byte sayaci
                    0x0F10: read_data_comb.eq(self.dbg_esc_in[0:8]),
                    0x0F11: read_data_comb.eq(self.dbg_esc_in[8:16]),
                    # 0x0F12-0x0F13: ESC cikis byte sayaci
                    0x0F12: read_data_comb.eq(self.dbg_esc_out[0:8]),
                    0x0F13: read_data_comb.eq(self.dbg_esc_out[8:16]),
                    # 0x0F14-0x0F23: ESC girisinin ilk 16 byte'i (capture)
                    0x0F14: read_data_comb.eq(self.dbg_cap[0]),
                    0x0F15: read_data_comb.eq(self.dbg_cap[1]),
                    0x0F16: read_data_comb.eq(self.dbg_cap[2]),
                    0x0F17: read_data_comb.eq(self.dbg_cap[3]),
                    0x0F18: read_data_comb.eq(self.dbg_cap[4]),
                    0x0F19: read_data_comb.eq(self.dbg_cap[5]),
                    0x0F1A: read_data_comb.eq(self.dbg_cap[6]),
                    0x0F1B: read_data_comb.eq(self.dbg_cap[7]),
                    0x0F1C: read_data_comb.eq(self.dbg_cap[8]),
                    0x0F1D: read_data_comb.eq(self.dbg_cap[9]),
                    0x0F1E: read_data_comb.eq(self.dbg_cap[10]),
                    0x0F1F: read_data_comb.eq(self.dbg_cap[11]),
                    0x0F20: read_data_comb.eq(self.dbg_cap[12]),
                    0x0F21: read_data_comb.eq(self.dbg_cap[13]),
                    0x0F22: read_data_comb.eq(self.dbg_cap[14]),
                    0x0F23: read_data_comb.eq(self.dbg_cap[15]),
                    # 0x0200-0x0203: IRQ Mask (simdilik salt-okunur 0)
                    # 0x0300-0x030F: RX Error Counters (simdilik salt-okunur 0)
                    # 0x0910-0x0917: DC System Time (simdilik salt-okunur 0)
                    # 0x0981: DC Activation (simdilik salt-okunur 0)
                    "default": [read_data_comb.eq(0x00),self.hit.eq(0)]
                }),
            #).Else(
            #    read_data_comb.eq(0x00),
            #),

            self.data_read.eq(read_data_comb),
        ]


if __name__ == "__main__":
    from migen.fhdl import verilog
    regs = ESCRegisterFile()
    print(verilog.convert(regs, ios={
        regs.address_read, regs.data_read,
        regs.address_write, regs.data_write, regs.write_en,
        regs.fp_address_out, regs.station_address,
        regs.al_control, regs.al_status, regs.al_status_code,
    }))
