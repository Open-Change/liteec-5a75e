#!/usr/bin/env python3
"""
EtherCAT Slave Processing Unit — datagram parser, on-the-fly.
... (yorumlar eskisi gibi)
"""
import os
from migen import *
from litex.soc.interconnect import stream
from liteeth.common import eth_phy_description
from ethercat_const import *

# 2026-12-09 TESHIS: PURE_PASSTHROUGH=1 iken ESC yolda kalir ama FSM hic
# parse etmez (IDLE'da kalir, saf pass-through). Boylece "ESC parse hatasi"
# ile "ESC modulu/timing hatasi" ayrilir. Rx>0 -> parse hatasi; Rx=0 -> modul.
PURE_PASSTHROUGH = os.environ.get("PURE_PASSTHROUGH", "0") == "1"
# 2026-12-09 TESHIS: PARSE_NO_MODIFY=1 iken FSM parse eder (state gecisleri
# calisir) ama cikis verisi HIC degistirilmez (source.data = sink.data).
# Rx>0 -> degistirme (WKC/memory) sorunu; Rx=0 -> FSM gecisleri sorunu.
PARSE_NO_MODIFY = os.environ.get("PARSE_NO_MODIFY", "0") == "1"
# 2026-12-09 TESHIS: NO_MEM_READ=1 iken DG_DATA memory'den okumaz (sink.data
# cikarir) ama WKC yine de degistirilir. Rx>0 -> memory read sorunu;
# Rx=0 -> WKC degistirme sorunu.
NO_MEM_READ = os.environ.get("NO_MEM_READ", "0") == "1"

state_map = {"IDLE": 0, "ETH_HEADER": 1, "ECAT_HDR": 2, "DG_CMD": 3,
                "DG_IDX": 4, "DG_ADDR": 5, "DG_LEN": 6, "DG_IRQ": 7,
                "DG_DATA": 8, "DG_WKC_LO": 9, "DG_WKC_HI": 10,
                "PASSTHROUGH": 11, "END": 12,"PREAMBLE":13}

class EtherCATSlavePU(Module):
    def __init__(self, read_latency=2):
        """..."""
        self.sink = sink = stream.Endpoint(eth_phy_description(8))
        self.source = source = stream.Endpoint(eth_phy_description(8))

        # --- fiziksel bellek arayuzu ---
        self.mem_address_read  = Signal(13)
        self.mem_data_read     = Signal(8)
        self.mem_address_write = Signal(13)
        self.mem_data_write    = Signal(8)
        self.mem_write_en      = Signal()

        # --- mantiksal bellek arayuzu ---
        self.mem_logical_address_read  = Signal(32)
        self.mem_logical_data_read     = Signal(8)
        self.mem_logical_address_write = Signal(32)
        self.mem_logical_data_write    = Signal(8)
        self.mem_logical_write_en      = Signal()

        # --- bellek stroblari (FMMU/SM) ---
        self.mem_data_phase       = Signal()
        self.mem_phys_read_stb    = Signal()
        self.mem_logical_read_stb = Signal()
        self.mem_last_data_byte   = Signal()

        # --- bellekten gelen durumlar ---
        self.mem_logical_would_hit = Signal()
        self.mem_logical_access_ok = Signal()

        # YENI: DG_LEN icin erken FMMU tespiti
        self.mem_logical_early_would_hit = Signal()

        # --- yapilandirma ---
        self.fp_address    = Signal(16, reset=0x0000) #fixme -
        self.alias_enable  = Signal()
        self.station_alias = Signal(16)

        # ... diger sinyaller eskisi gibi ...
        self.wkc            = Signal(16)
        self.ethercat_count = Signal(32)
        self.datagram_count = Signal(8)
        # 2026-12-17 TESHIS: ESC giris/cikis byte sayaclari
        self.dbg_in_bytes  = Signal(16)
        self.dbg_out_bytes = Signal(16)
        # 2026-12-17 TESHIS: ESC girisinin ilk 16 byte'i (preamble var mi?)
        self.dbg_cap = [Signal(8) for _ in range(16)]
        self.dbg_cap_idx = Signal(5)
        self.dbg_state      = Signal(8)
        self.dbg_cmd        = Signal(8)
        self.dbg_addr       = Signal(32)
        self.dbg_dg_len     = Signal(11)
        self.dbg_cmd_match  = Signal()

        fsm = FSM(reset_state="IDLE")
        self.submodules.fsm = fsm




        # ... tum FSM register'lari eskisi gibi ...
        eth_byte_count  = Signal(4)
        addr_byte_count = Signal(3)
        ethertype_low   = Signal(8)
        ethertype_high  = Signal(8)

        dg_cmd_reg  = Signal(8,reset=0)
        dg_idx_reg  = Signal(8,reset=0)
        self.dg_addr_reg = dg_addr_reg = Signal(32,reset=0)
        dg_len_raw  = Signal(16,reset=0)

        cmd      = Signal(8,reset=0)
        idx      = Signal(8,reset=0)
        addr     = Signal(32,reset=0)
        dg_len   = Signal(11,reset=0)
        more_bit = Signal(reset=0)

        read_byte_idx  = Signal(11)
        write_byte_idx = Signal(11)
        data_byte_count = Signal(11)

        wkc_carry         = Signal()
        self.dg_access_ok = Signal()
        wkc_lo_saved      = Signal(8)

        # ... komut siniflandiricilari eskisi gibi ...
        cmd_is_read      = Signal()
        cmd_is_write     = Signal()
        cmd_is_logical   = Signal()
        cmd_is_broadcast = Signal()
        cmd_is_auto_inc  = Signal()
        cmd_match        = Signal()
        cmd_incr_adp     = Signal()

        addr_position    = Signal(16)
        addr_offset      = Signal(16)
        tx_data          = Signal(8)

        dg_cmd_is_broadcast = Signal()
        dg_cmd_is_auto_inc  = Signal()
        dg_cmd_is_logical   = Signal()

        self.transfer = transfer = Signal()

        total_ecat_len = Signal(16,reset=0)
        total_ecat_counter = Signal(16,reset=0)

        self.comb += [
            sink.ready.eq(source.ready),
            transfer.eq(sink.valid & source.ready),
        ]

        # 2026-12-17 TESHIS: ESC giris/cikis byte sayaclari
        self.sync += [
            If(sink.valid & sink.ready,     self.dbg_in_bytes.eq(self.dbg_in_bytes + 1)),
            If(source.valid & source.ready, self.dbg_out_bytes.eq(self.dbg_out_bytes + 1)),
        ]

        # 2026-12-17 TESHIS: ESC girisinin ilk 16 byte'ini yakala (frame basi)
        self.sync += [
            If(sink.valid & sink.ready,
                If(self.dbg_cap_idx < 16,
                    Case(self.dbg_cap_idx, {i: self.dbg_cap[i].eq(sink.data) for i in range(16)}),
                    self.dbg_cap_idx.eq(self.dbg_cap_idx + 1),
                ),
                If(sink.last,
                    self.dbg_cap_idx.eq(0),
                ),
            ),
        ]

        sfd_found = Signal()

        self.sync += [
            sfd_found.eq(
                fsm.ongoing("PREAMBLE") &
                sink.valid &
                (sink.data == 0xD5)
            )
        ]

        self.comb += [
            # cmd'den siniflandirma
            # 2026-12-10 KRITIK DUZELTME (kök neden #13): LRW (0x0C) hem read
            # hem write'tir; BRW/FPRW/APRW de oyle. Eski kodda bu komutlar
            # cmd_is_read/cmd_is_write listelerinde YOKTU -> LRW'de rd_stb=0,
            # wr_en=0 -> hicbir sey yapilmiyordu -> WKC=0 -> lcec timeout.
            cmd_is_read.eq((cmd == EC_CMD_APRD) | (cmd == EC_CMD_FPRD) |
                          (cmd == EC_CMD_BRD)  | (cmd == EC_CMD_LRD) |
                          (cmd == EC_CMD_APRW) | (cmd == EC_CMD_FPRW) |
                          (cmd == EC_CMD_BRW)  | (cmd == EC_CMD_LRW)),
            cmd_is_write.eq((cmd == EC_CMD_APWR) | (cmd == EC_CMD_FPWR) |
                           (cmd == EC_CMD_BWR)  | (cmd == EC_CMD_LWR) |
                           (cmd == EC_CMD_APRW) | (cmd == EC_CMD_FPRW) |
                           (cmd == EC_CMD_BRW)  | (cmd == EC_CMD_LRW)),
            cmd_is_logical.eq((cmd == EC_CMD_LRD) | (cmd == EC_CMD_LWR) |
                             (cmd == EC_CMD_LRW)),
            cmd_is_broadcast.eq((cmd == EC_CMD_BRD) | (cmd == EC_CMD_BWR) |
                               (cmd == EC_CMD_BRW)),
            cmd_is_auto_inc.eq((cmd == EC_CMD_APRD) | (cmd == EC_CMD_APWR) |
                              (cmd == EC_CMD_APRW)),
            cmd_incr_adp.eq(cmd_is_auto_inc ),

            # dg_cmd_reg'den siniflandirma
            dg_cmd_is_broadcast.eq((dg_cmd_reg == EC_CMD_BRD) | (dg_cmd_reg == EC_CMD_BWR) |
                                   (dg_cmd_reg == EC_CMD_BRW)),
            dg_cmd_is_auto_inc.eq((dg_cmd_reg == EC_CMD_APRD) | (dg_cmd_reg == EC_CMD_APWR) |
                                  (dg_cmd_reg == EC_CMD_APRW)),
            dg_cmd_is_logical.eq((dg_cmd_reg == EC_CMD_LRD) | (dg_cmd_reg == EC_CMD_LWR) |
                                 (dg_cmd_reg == EC_CMD_LRW)),

            addr_position.eq(addr[0:16]),
            addr_offset.eq(addr[16:32]),
        ]

        self.comb += [
            # Varsayilan olarak cekirdek FIFO'dan HER ZAMAN bayt almaya hazir,
            # boylece Crossbar matrisinin ag akisini tikamaz
            #sink.ready.eq(source.ready),

            # Varsayilan olarak valid ve veri giristen cikisa dogrudan aktarilir
            source.valid.eq(sink.valid),
            source.last.eq(sink.last),
            # 2026-12-10 FCS DUZELTME: 8-bit veri yolunda her byte tam gecerli
            # -> last_be=1. LiteEth CRC32 Checker/Inserter (router'da FCS
            # yeniden hesaplama) bu alana bagli; 0 olursa CRC yanlis hesaplanir.
            source.last_be.eq(1),
            # Dahili bellek icin guvenli varsayilanlar
            self.mem_write_en.eq(0),
            self.mem_logical_write_en.eq(0),
            self.mem_data_phase.eq(0),
            self.mem_last_data_byte.eq(0),
            self.fp_address.eq(1) #fixme
        ]

        # ------------------------------------------------------------------
        # Bellek adresleri: okuma ve yazma icin ayri
        # ------------------------------------------------------------------
        self.comb += [
            # OKUMA adresi: prefetch ile
            self.mem_address_read.eq(addr_offset + read_byte_idx),
            self.mem_logical_address_read.eq(addr + read_byte_idx),

            # YAZMA adresi: sink.data ile senkron
            self.mem_address_write.eq(addr_offset + write_byte_idx),
            self.mem_logical_address_write.eq(addr + write_byte_idx),
        ]

        #rd_strobe = Signal()
        #self.comb += [
        #    rd_strobe.eq(cmd_match & cmd_is_read & (dg_len != 0) &
        #                (fsm.ongoing("DG_IRQ") | fsm.ongoing("DG_DATA"))),
        #    self.mem_phys_read_stb.eq(rd_strobe & ~cmd_is_logical),
        #    self.mem_logical_read_stb.eq(rd_strobe & cmd_is_logical),
        #]

        # OLDU:
        rd_strobe = Signal()
        early_rd_strobe = Signal()
        self.comb += [
            # BRAM 2 cevrim gecikmeye sahip (bram_read_addr_reg + sync port).
            # Bayt 0 DG_IRQ[0]'da okunmaya baslanmali — cmd_match onaylanmadan once.
            # cmd_is_logical ve cmd_is_read zaten dogru (DG_IDX'te kuruldu).
            #early_rd_strobe.eq(
            #    cmd_is_logical & cmd_is_read & (dg_len != 0) &
            #    fsm.ongoing("DG_IRQ") & (eth_byte_count == 0)
            #)
            # 2026-12-17 DUZELTME: DG_IRQ byte 0'da cmd_match hala DG_LEN
            # byte 1'de hesaplanan DEGER'dir (o anda addr henuz guncellenmemis
            # -> eski addr + eski read_byte_idx). Ilk datagramda tesadufen 1,
            # sonraki datagramlarda 0 olur -> early strobe kacar -> cevabin
            # ilk bayti bayat kalir. Mantiksal komutlar icin guncel adresle
            # hesaplanan mem_logical_would_hit kullanilir.
            early_rd_strobe.eq(
                cmd_is_read & (dg_len != 0) &
                fsm.ongoing("DG_IRQ") & (eth_byte_count == 0) &
                Mux(cmd_is_logical, self.mem_logical_would_hit, cmd_match)
            ),

            #early_rd_strobe.eq(
            #    cmd_is_read & (dg_len != 0) &
            #    fsm.ongoing("DG_LEN") & (eth_byte_count == 1)   # DG_LEN son cevrimi
            #),
            rd_strobe.eq(
                (cmd_match & cmd_is_read & (dg_len != 0) &
                (fsm.ongoing("DG_IRQ") | fsm.ongoing("DG_DATA"))) |
                early_rd_strobe
            ),
            self.mem_phys_read_stb.eq(rd_strobe & ~cmd_is_logical),
            self.mem_logical_read_stb.eq(rd_strobe & cmd_is_logical),
        ]


        wkc_inc    = Signal()
        wkc_lo_sum = Signal(9)
        wkc_hi_sum = Signal(9)

        self.comb += [
            wkc_inc.eq(cmd_match & (dg_len != 0) &
                      (~cmd_is_logical | self.dg_access_ok)),
            wkc_lo_sum.eq(sink.data + wkc_inc),
            wkc_hi_sum.eq(sink.data + wkc_carry),
        ]


        self.comb += [
            self.dbg_cmd.eq(dg_cmd_reg),
            self.dbg_addr.eq(addr),
            self.dbg_dg_len.eq(dg_len),
            self.dbg_cmd_match.eq(cmd_match),
            # PARSE_NO_MODIFY=1: cikis verisi degistirilmez (teshis).
            source.data.eq(Mux(PARSE_NO_MODIFY, sink.data, tx_data)),
            source.last.eq(sink.last),
        ]


        for name, val in state_map.items():
            self.comb += If(fsm.ongoing(name), self.dbg_state.eq(val))

        self.sync += [
            If(fsm.ongoing("DG_WKC_HI") & transfer,
                self.wkc.eq(Cat(wkc_lo_saved, wkc_hi_sum[0:8])))
        ]

        # ============================ FSM ============================

        fsm.act("IDLE",
            self.mem_write_en.eq(0),
            self.mem_logical_write_en.eq(0),
            self.mem_data_phase.eq(0),
            self.mem_last_data_byte.eq(0),

            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer & ~PURE_PASSTHROUGH,
                NextValue(eth_byte_count, 1),
                NextValue(cmd_match, 0),
                NextValue(self.dg_access_ok, 0),
                NextValue(wkc_carry, 0),
                NextValue(self.datagram_count, 0),
                # 2026-12-09 KRITIK DUZELTME: RGMII PHY preamble'i (7x55+D5)
                # SIYIRIR; ESC'ye frame dst MAC'ten baslar. Eski kod her zaman
                # PREAMBLE state'ine gidip 0xD5 bekliyordu -> preamble hic
                # gelmedigi icin ESC frame'i HIC parse etmiyordu -> WKC=0 ->
                # master slave gormuyordu (Rx=0). Simdi: ilk byte 0x55 ise
                # gercek preamble var (PREAMBLE), degilse dogrudan ETH_HEADER.
                If(sink.data == 0x55,
                    NextState("PREAMBLE")
                ).Else(
                    NextState("ETH_HEADER")
                )
            )
        )

        # Yeni PREAMBLE durumu ekleniyor:
        fsm.act("PREAMBLE",
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                If(sink.data == 0xD5,
                    NextValue(eth_byte_count, 0),  # <- EKLE
                    NextState("ETH_HEADER")
                ).Else(
                    NextValue(eth_byte_count, eth_byte_count + 1)  # <- TASI
                ),
                If(sink.last,
                    NextState("IDLE")
                )
            )
        )

        fsm.act("ETH_HEADER",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                If(eth_byte_count == 12, NextValue(ethertype_high, sink.data)),
                If(eth_byte_count == 13, NextValue(ethertype_low, sink.data)),
                NextValue(eth_byte_count, eth_byte_count + 1),
                If(eth_byte_count == 13,
                    If((sink.data == (ETHERTYPE_ECAT & 0xFF )) &
                       (ethertype_high == (ETHERTYPE_ECAT >> 8)),
                        NextValue(eth_byte_count, 0),
                        NextState("ECAT_HDR")
                    ).Else(
                        NextState("PASSTHROUGH")
                    )
                )
        #    )#.Else(
             #   NextState("IDLE")
            )
        )

        #fsm.act("ETH_HEADER",
        #    sink.ready.eq(1),
        #    source.valid.eq(sink.valid),
        #    tx_data.eq(sink.data),

        #    If(transfer,
                # Baytlari kayan pencerede kaydir:
                # ethertype_low onceki valid cevrimindekini hatirlar
        #        NextValue(ethertype_low, sink.data),

                # Kontrol: onceki cevrimde valid 0x88 miydi,
                # simdi 0xA4 mu geldi?
        #        If((ethertype_low == 0x88) & (sink.data == 0xA4),
        #            NextValue(eth_byte_count, 0),
        #            NextState("ECAT_HDR") # EVET, DOGRU ETHERCAT! (Durum 2)
        #        ),

                # Guvenlik mantigi: frame aniden bittiyse ve biz
                # hala 0x88A4 bulamadiysak — IDLE'a don
        #        If(sink.last,
        #            NextState("IDLE")
        #        )
        #    )
        #)


        fsm.act("ECAT_HDR",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                If(eth_byte_count == 0,
                    NextValue(eth_byte_count, 1)
                ).Elif(eth_byte_count == 1,
                    NextValue(eth_byte_count, 0),
                    NextState("DG_CMD")
                )
            )#.Else(
             #   NextState("IDLE")
            #)
        )

        fsm.act("DG_CMD",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                NextValue(dg_cmd_reg, sink.data),
                NextValue(self.dg_access_ok, 0),
                NextValue(self.datagram_count, self.datagram_count + 1),
                NextState("DG_IDX")
            )#.Else(
             #   NextState("IDLE")
            #)
        )

        fsm.act("DG_IDX",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                NextValue(dg_idx_reg, sink.data),
                NextValue(cmd, dg_cmd_reg),
                NextValue(addr_byte_count, 0),
                NextValue(dg_addr_reg, 0),
                NextState("DG_ADDR")
            )#.Else(
             #   NextState("IDLE")
            #)
        )

        adp_lo_sum = Signal(9)
        adp_carry  = Signal()
        self.comb += adp_lo_sum.eq(sink.data + 1)

        #fsm.act("DG_ADDR",
        #    #sink.ready.eq(1),
        #    source.valid.eq(sink.valid),
        #    tx_data.eq(sink.data),
        #    If(transfer,
        #       If(cmd_incr_adp & (addr_byte_count == 0),
        #            tx_data.eq(adp_lo_sum[0:8]),
        #            NextValue(adp_carry, adp_lo_sum[8]),
        #        ).Elif(cmd_incr_adp & (addr_byte_count == 1),
        #            tx_data.eq(sink.data + adp_carry),
        #            NextValue(adp_carry, 0),
        #        ),
        #        NextValue(dg_addr_reg,
        #                  dg_addr_reg | (sink.data << (addr_byte_count << 3))),
        #        NextValue(addr_byte_count, addr_byte_count + 1),
        #        If(addr_byte_count == 3,
        #            #NextValue(addr,dg_addr_reg),
        #            NextValue(eth_byte_count, 0),
        #            NextState("DG_LEN"))
        #    )#.Else(
             #   NextState("IDLE")
            #)
        #)

        fsm.act("DG_ADDR",
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                If(cmd_incr_adp & (addr_byte_count == 0),
                    tx_data.eq(adp_lo_sum[0:8]),
                    NextValue(adp_carry, adp_lo_sum[8]),
                ).Elif(cmd_incr_adp & (addr_byte_count == 1),
                    tx_data.eq(sink.data + adp_carry),
                    NextValue(adp_carry, 0),
                ),

                # bayti en yuksek konuma kaydir, gerisini saga kaydir
                #NextValue(dg_addr_reg, Cat(dg_addr_reg[8:32], sink.data)),
                Case(addr_byte_count, {
                    0: NextValue(dg_addr_reg[0:8],   sink.data),
                    1: NextValue(dg_addr_reg[8:16],  sink.data),
                    2: NextValue(dg_addr_reg[16:24], sink.data),
                    3: NextValue(dg_addr_reg[24:32], sink.data),
                }),
                NextValue(addr_byte_count, addr_byte_count + 1),
                If(addr_byte_count == 3,
                    NextValue(eth_byte_count, 0),
                    NextState("DG_LEN"))
            )
        )


        # ============================== KRITIK DUZELTME ==============================
        fsm.act("DG_LEN",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                If(eth_byte_count == 0,
                    NextValue(dg_len_raw, sink.data),
                    NextValue(eth_byte_count, 1)
                ).Elif(eth_byte_count == 1,
                    NextValue(dg_len_raw, dg_len_raw | (sink.data << 8)),
                    NextValue(dg_len,   (dg_len_raw | (sink.data << 8)) & 0x7FF),
                    NextValue(more_bit, (dg_len_raw | (sink.data << 8)) >> 15),

                    # KRITIK: ONCE addr'i guncelle, SONRA cmd_match icin kullan
                    NextValue(addr, dg_addr_reg),

                    NextValue(data_byte_count, 0),
                    NextValue(eth_byte_count, 0),
                    NextValue(read_byte_idx, 0),
                    NextValue(write_byte_idx, 0),

                    # Erken cmd_match tespiti
                    # self.mem_logical_early_would_hit kullan - dogrudan dg_addr_reg'e bagli
                    If(dg_cmd_is_broadcast,
                        NextValue(cmd_match, 1)
                    ).Elif(dg_cmd_is_auto_inc,
                        NextValue(cmd_match, dg_addr_reg[0:16] == 0x0000)
                    ).Elif(dg_cmd_is_logical,
                        NextValue(cmd_match, self.mem_logical_early_would_hit)
                    ).Else(
                        NextValue(cmd_match,
                            (dg_addr_reg[0:16] == self.fp_address) |
                            (self.alias_enable & (dg_addr_reg[0:16] == self.station_alias)))
                    ),
                    NextState("DG_IRQ")
                )
            )#.Else(
             #   NextState("IDLE")
            #)
        )


        fsm.act("DG_IRQ",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If(transfer,
                If(eth_byte_count == 0,
                    # IRQ_lo: addr zaten guncellendi -> mantiksal komutlar icin cmd_match'i sabitle
                    # dg_access_ok icin mantiksal erisim kontrolu
                    If(cmd_is_logical,
                        #cmd_match.eq(1),#self.mem_logical_would_hit),
                        NextValue(cmd_match, self.mem_logical_would_hit),  # <- DUZELTME
                        If(self.mem_logical_access_ok,
                            NextValue(self.dg_access_ok, 1),
                        )
                    ).Else(
                        NextValue(self.dg_access_ok, cmd_match)
                    ),
                    NextValue(read_byte_idx, read_byte_idx + 1),
                    NextValue(eth_byte_count, 1),
                    self.mem_data_phase.eq(1),
                    ).Elif(eth_byte_count == 1,
                    NextValue(eth_byte_count, 0),
                    NextValue(read_byte_idx, read_byte_idx + 1),
                    self.mem_data_phase.eq(1),
                    If(dg_len == 0,
                        NextState("DG_WKC_LO")
                    ).Else(
                        NextState("DG_DATA")
                    ),
                )
            )#.Else(
             #   NextState("IDLE")
            #)
        )


        # Bayrak: BRAM'den gelen veri kullanilsin mi?
        #use_bram_data = Signal()
        #self.comb += [
            # BRAM verisi IRQ_lo'dan read_latency bayt sonra hazir
            # IRQ_lo (idx=0), IRQ_hi (idx=1), Data[0] (idx=2) -> latency=2 -> Data[2]'den itibaren kullan
        #    use_bram_data.eq(data_byte_count >= read_latency)
        #]

        fsm.act("DG_DATA",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            self.mem_data_phase.eq(1),
            If(transfer,
                # OKUMA: BRAM verisiyle degistir (hazir oldugunda)
                # NO_MEM_READ=1: memory read atlanir (teshis), sink.data cikar.
                If(cmd_match & cmd_is_read & ~NO_MEM_READ,
                    If(cmd_is_logical,
                        tx_data.eq(self.mem_logical_data_read)
                    ).Else(
                        tx_data.eq(self.mem_data_read)
                    ),
                ),

                # YAZMA: hemen (sink.data -> BRAM, write pipeline uzerinden)
                If(cmd_match & cmd_is_write,
                    If(cmd_is_logical,
                        # Adres zaten write_byte_idx ile kombinasyonel kuruldu
                        self.mem_logical_data_write.eq(sink.data),
                        self.mem_logical_write_en.eq(1),
                    ).Else(
                        self.mem_data_write.eq(sink.data),
                        self.mem_write_en.eq(1),
                    )
                ),

                # Mantiksal komutlar icin dg_access_ok guncelle (okuma boyunca)
                If(cmd_is_logical & self.mem_logical_access_ok,
                    NextValue(self.dg_access_ok, 1)
                ),

                # Sayaclari artir
                NextValue(read_byte_idx, read_byte_idx + 1),      # Siradakini prefetch et
                NextValue(write_byte_idx, write_byte_idx + 1),    # Mevcut olani yaz
                NextValue(data_byte_count, data_byte_count + 1),  # Ana sayac

                # Veri fazinin sonu
                If(data_byte_count == (dg_len - 1),
                    self.mem_last_data_byte.eq(1),
                    NextValue(data_byte_count, 0), # Veri sayacini sifirla
                    NextState("DG_WKC_LO")
                ),

                #If(data_byte_count == 1,
                #    self.mem_last_data_byte.eq(1),
                #    NextValue(data_byte_count, 0), # Veri sayacini sifirla
                #    NextState("DG_WKC_LO")         # Durum 9'a gec!
                #)
            )#.Else(
             #   NextState("IDLE")
            #)
        )

        fsm.act("DG_WKC_LO",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            If(transfer,
                tx_data.eq(wkc_lo_sum[0:8]),
                NextValue(wkc_lo_saved, wkc_lo_sum[0:8]),
                NextValue(wkc_carry, wkc_lo_sum[8]),
                NextState("DG_WKC_HI")
            )#.Else(
             #   NextState("IDLE")
            #)
        )

        fsm.act("DG_WKC_HI",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            If(transfer,
                tx_data.eq(wkc_hi_sum[0:8]),
                NextValue(wkc_carry, 0),
                If(more_bit,
                    # Datagram zinciri: siradakine gec
                    NextValue(cmd_match, 0),
                    NextValue(self.dg_access_ok, 0),
                    NextValue(data_byte_count, 0),
                    NextState("DG_CMD")
                #)
                #.Elif(sink.last),
                #    NextValue(self.ethercat_count, self.ethercat_count + 1),
                #    NextState("IDLE")
                ).Else(
                    NextValue(self.ethercat_count, self.ethercat_count + 1),
                    NextState("PASSTHROUGH")
                )
            )#.Else(
             #   NextState("IDLE")
            #)
        )

        fsm.act("PASSTHROUGH",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If((sink.last | sink.last), NextState("IDLE"))
        )

        fsm.act("END",
            #sink.ready.eq(1),
            source.valid.eq(sink.valid),
            tx_data.eq(sink.data),
            If((sink.last | sink.last), NextState("IDLE"))
            #If(~sink.valid, NextState("IDLE"))
        )
