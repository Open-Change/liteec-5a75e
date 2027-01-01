#!/usr/bin/env python3
"""
ESCMemory — FMMU ve SyncManager entegrasyonlu ESC bellegi.

16KB adres alani:
  0x0000-0x0FFF  register'lar (FMMU 0x0600+, SM 0x0800+ — BRAM'i atlayarak yakalanir)
  0x1000-0x1FFF  DPRAM Buffer 0
  0x2000-0x3FFF  SM shadow buffer'lari (sadece SM cevirisi ile erisilir)

BRAM okuma gecikmesi = 1 cevrim (async_read=False).
BRAM yazma gecikmesi = 2 cevrim (iki asamali adres/veri/we pipeline).
"""
from migen import *
from ethercat_const import *
from ethercat_fmmu import EtherCATFMMUManager
from ethercat_sm import EtherCATSyncManagerManager
from ethercat_registers import ESCRegisterFile
from ethercat_sii import *
from litex.soc.integration.common import get_mem_data



class ESCMemory(Module):
    def __init__(self, fmmu_start=EC_FMMU_START, fmmu_count=EC_FMMU_COUNT,
                 sm_start=EC_SM_START, sm_count=EC_SM_COUNT, bram_latency_2=True):
        # --- PU: fiziksel erisim ---
        self.address_read  = Signal(13)
        self.data_read     = Signal(8)
        self.address_write = Signal(13)
        self.data_write    = Signal(8)
        self.write_en      = Signal()
        # --- PU: mantiksal erisim ---
        self.logical_address_read  = Signal(32)
        self.logical_data_read     = Signal(8)
        self.logical_address_write = Signal(32)
        self.logical_data_write    = Signal(8)
        self.logical_write_en      = Signal()
        # --- PU: stroblar ---
        self.data_phase       = Signal()
        self.phys_read_stb    = Signal()
        self.logical_read_stb = Signal()
        self.last_data_byte   = Signal()

        # --- PU'ya durumlar ---
        self.logical_would_hit = Signal()
        self.logical_early_would_hit = Signal()
        self.logical_access_ok = Signal()
        # --- disa teshis ---
        self.sm_irq         = Signal()
        self.fp_address_out = Signal(16)
        self.transfer       = Signal()

        # --- PDI (Process Data Interface) veri yolu ---
        # PDI modulu BRAM'e yazar (proc_data_in) ve BRAM'den okur (proc_data_out)
        self.proc_data_in   = Signal(8)   # PDI -> BRAM (yazilacak)
        self.proc_data_out  = Signal(8)   # BRAM -> PDI (okunan)

        # --- PDI kontrol arayuzu (SM manager'a gider) ---
        self.proc_addr           = Signal(13)
        self.proc_read_en        = Signal()
        self.proc_write_en       = Signal()
        self.proc_data_valid     = Signal()
        self.proc_last_data_byte = Signal()
        fmmu_end = fmmu_start + EC_FMMU_SIZE * fmmu_count
        sm_end   = sm_start + EC_SM_SIZE * sm_count

        def in_window(addr, base, end):
            return (addr >= base) & (addr < end)

        # ------------------------------------------------------------------
        # Cekirdek ESC register'lari
        # ------------------------------------------------------------------
        self.submodules.regs = regs = ESCRegisterFile(fmmu_start=0x0600, fmmu_count=EC_FMMU_COUNT, sm_start=0x0800, sm_count=EC_SM_COUNT)
        #eeprom_words = get_mem_data(
        #    "./siitool/examples/colorlight4fmmu.bin",
        #    data_width = 32,          # SII — 16-bit kelimeler
        #    endianness = "little",    # little-endian, spesifikasyondaki gibi
        #)
        # SII binary yoksa bos EEPROM (0xFFFF) ile devam et; varsa yukle.
        import os as _os
        _sii_path = "./siitool/examples/colorlight4fmmu.bin"
        if _os.path.exists(_sii_path):
            eeprom_words = load_sii_bin(_sii_path)
        else:
            print("UYARI: SII binary yok ({}), bos EEPROM kullaniliyor".format(_sii_path))
            eeprom_words = [0xFFFF] * 128
        self.submodules.sii = sii = SIIInterface(eeprom_words=eeprom_words)
        self.station_alias_out = Signal(16)
        self.alias_enable_out  = Signal()
        self.comb += [
            self.station_alias_out.eq(regs.station_alias_out),
            self.alias_enable_out.eq(regs.alias_enable_out),
            self.fp_address_out.eq(regs.fp_address_out),
        ]

        # ------------------------------------------------------------------
        # FMMU + SM
        # ------------------------------------------------------------------
        self.submodules.fmmu = fmmu = EtherCATFMMUManager(
            start_addr=fmmu_start, size=EC_FMMU_SIZE, count=fmmu_count)
        self.submodules.sm = sm = EtherCATSyncManagerManager(
            start_addr=sm_start, size=EC_SM_SIZE, count=sm_count)

        # FMMU: mantiksal adres
        # 2026-12-17 DUZELTME (PDI/PDO +2 byte kaymasi):
        # LRW hem okuma hem yazma oldugu icin okuma ve yazma adresleri FARKLI
        # (read_byte_idx = write_byte_idx + 2, BRAM okuma gecikmesi 2). Tek FMMU
        # girisi ile okuma strobu yazma adresini kullaniyordu -> okunan veri
        # 2 byte geriden geliyordu. COZUM: yazma yolu icin ikinci FMMU
        # (ayni yapilandirma register'lari, ayni yazma stroblari).
        self.submodules.fmmu_w = fmmu_w = EtherCATFMMUManager(
            start_addr=fmmu_start, size=EC_FMMU_SIZE, count=fmmu_count)
        self.comb += [
            # okuma FMMU'su: her zaman OKUMA adresi
            fmmu.logical_addr_in.eq(self.logical_address_read),
            fmmu.data_phase.eq(self.data_phase),
            fmmu.cmd_read.eq(self.logical_read_stb),
            fmmu.cmd_write.eq(self.logical_write_en),
            fmmu.reg_write_addr.eq(self.address_write),
            fmmu.reg_write_data.eq(self.data_write),
            fmmu.reg_write_en.eq(
                self.write_en & in_window(self.address_write, fmmu_start, fmmu_end)),
            fmmu.reg_read_addr.eq(self.address_read),
            # yazma FMMU'su: her zaman YAZMA adresi (ayni yapilandirma)
            fmmu_w.logical_addr_in.eq(self.logical_address_write),
            fmmu_w.data_phase.eq(self.data_phase),
            fmmu_w.cmd_read.eq(self.logical_read_stb),
            fmmu_w.cmd_write.eq(self.logical_write_en),
            fmmu_w.reg_write_addr.eq(self.address_write),
            fmmu_w.reg_write_data.eq(self.data_write),
            fmmu_w.reg_write_en.eq(
                self.write_en & in_window(self.address_write, fmmu_start, fmmu_end)),
            fmmu_w.reg_read_addr.eq(self.address_read),
            self.logical_would_hit.eq(fmmu.any_would_hit | fmmu_w.any_would_hit),
            self.logical_early_would_hit.eq(fmmu.any_would_hit | fmmu_w.any_would_hit),
            self.logical_access_ok.eq((fmmu.any_hit & fmmu.access_ok) |
                                      (fmmu_w.any_hit & fmmu_w.access_ok)),

        ]
        # ------------------------------------------------------------------
        # SII
        # ------------------------------------------------------------------

        self.comb += [
            sii.address_read.eq(self.address_read),
            sii.address_write.eq(self.address_write),
            sii.data_write.eq(self.data_write),
            sii.write_en.eq(self.write_en),
            sii.dgram_end.eq(self.last_data_byte),     # <- yeni
        ]

        # ------------------------------------------------------------------
        # Birlesik ag adresi
        # ------------------------------------------------------------------
        net_write = Signal()
        rd_addr13 = Signal(13)
        wr_addr13 = Signal(13)
        self.comb += [
            net_write.eq(self.write_en |
                         (self.logical_write_en & fmmu_w.access_ok)),
            rd_addr13.eq(Mux(self.logical_read_stb,
                             fmmu.final_phys_addr, self.address_read)),
            wr_addr13.eq(Mux(self.logical_write_en,
                             fmmu_w.final_phys_addr, self.address_write)),
        ]

        # SM: ag tarafi
        self.comb += [
            # 2026-12-17: yazma ve okuma adresleri AYRI (LRW'de 2 byte fark var)
            sm.ecat_addr.eq(wr_addr13),
            sm.ecat_addr_rd.eq(rd_addr13),
            sm.ecat_data_phase.eq(self.data_phase),
            sm.ecat_write_en.eq(net_write),
            sm.ecat_read_en.eq(self.phys_read_stb |
                               (self.logical_read_stb & fmmu.access_ok)),
            sm.ecat_last_data_byte.eq(self.last_data_byte),
            sm.ecat_reg_addr.eq(Mux(self.write_en,
                                    self.address_write, self.address_read)),
            sm.ecat_reg_write_data.eq(self.data_write),
            sm.ecat_reg_write_en.eq(
                self.write_en & in_window(self.address_write, sm_start, sm_end)),
            # PDI arayuzu: disaridan (ProcessDataInterface) baglanir
            sm.proc_addr.eq(self.proc_addr),
            sm.proc_read_en.eq(self.proc_read_en),
            sm.proc_write_en.eq(self.proc_write_en),
            sm.proc_data_valid.eq(self.proc_data_valid),
            sm.proc_last_data_byte.eq(self.proc_last_data_byte),
            sm.pdi_reg_addr.eq(0),
            sm.pdi_reg_write_data.eq(0),
            sm.pdi_reg_write_en.eq(0),
            self.sm_irq.eq(sm.irq_out),
            # SM aktivasyon (master activate register'ini yazdiysa)
            regs.sm0_activated.eq(sm.channels[0].activate),
            regs.sm1_activated.eq(sm.channels[1].activate),
            regs.sm2_activated.eq(sm.channels[2].activate),
            regs.sm3_activated.eq(sm.channels[3].activate),
            # SM yapilandirma (Length > 0 ve Control != 0 ise)
            # SOES mantigi: master PSA/Length/Control yazmadan gecis reddedilir
            regs.sm0_configured.eq(
                (sm.channels[0].length != 0) & (sm.channels[0].control != 0)),
            regs.sm1_configured.eq(
                (sm.channels[1].length != 0) & (sm.channels[1].control != 0)),
            regs.sm2_configured.eq(
                (sm.channels[2].length != 0) & (sm.channels[2].control != 0)),
            regs.sm3_configured.eq(
                (sm.channels[3].length != 0) & (sm.channels[3].control != 0)),
        ]

        # ------------------------------------------------------------------
        # BRAM 16KB: bir okuma portu (sync), bir yazma portu (sync).
        # ------------------------------------------------------------------
        self.mem= mem = Memory(8, 16384)
        self.rd_port = rd_port= mem.get_port()
        self.wr_port = wr_port = mem.get_port(write_capable=True)
        self.specials += mem, rd_port, wr_port

        # ------------------------------------------------------------------
        # BRAM okuma: adres KOMBINASYONEL.
        # rd_port adresi kendi icinde kilitler => gecikme = 1 cevrim.
        # ------------------------------------------------------------------
        bram_read_addr_reg = Signal(14)

        self.sync += [
            If(self.logical_read_stb,
                # 2026-12-17 DUZELTME: SM (shadow buffer) eslemesi okuma
                # yolunda da uygulanmali; aksi halde TxPDO (SM3) okumasi
                # rotasyon sonrasi yanlis buffer'dan (0x1180) okunuyordu.
                bram_read_addr_reg.eq(Mux(sm.any_ecat_sel_rd,
                                          sm.final_ecat_bram_addr_rd,
                                          fmmu.final_phys_addr)),
            ).Else(
                # 2026-12-10 KRITIK DUZELTME (kök neden #12, read yolu):
                # PDI SM2'yi okurken sm.any_proc_sel=1 oluyordu ve network
                # read'i SM2 shadow'a yonlendiriliyordu (cift byte'lar 0x00
                # donuyordu). COZUM: network physical read'e (phys_read_stb)
                # ONCELIK ver; PDI read'i sadece network read yokken yap.
                bram_read_addr_reg.eq(Mux(self.phys_read_stb,
                    # Network physical read: SM shadow (SM2/SM3) veya fiziksel
                    Mux(sm.any_ecat_sel_rd, sm.final_ecat_bram_addr_rd,
                        self.address_read),
                    # PDI read: SM shadow; aksi halde fiziksel adres
                    Mux(sm.any_proc_sel, sm.final_proc_bram_addr,
                        self.address_read))),
            ),
        ]
        self.comb += rd_port.adr.eq(bram_read_addr_reg)


        #self.comb += [
        #    If(self.logical_read_stb,
        #        bram_read_addr.eq(fmmu.final_phys_addr),
        #    ).Else(
        #        bram_read_addr.eq(Mux(sm.any_ecat_sel,
        #                              sm.final_ecat_bram_addr,
        #                              self.address_read)),
        #    ),
        #    rd_port.adr.eq(bram_read_addr),
        #]

        # ------------------------------------------------------------------
        # BRAM yazma: S1 -> S2 -> S3 pipeline (adres/veri/we senkron).
        # ------------------------------------------------------------------
        bram_write_addr_s2 = Signal(14)
        bram_write_addr_s3 = Signal(14)
        wr_we_s2  = Signal()
        wr_dat_s2 = Signal(8)
        wr_we_s3  = Signal()
        wr_dat_s3 = Signal(8)

        # 2026-12-10 KRITIK DUZELTME (kök neden #12): PDI (loopback) SM3'e
        # yazarken sm.any_proc_sel=1 oluyordu ve eski mux network write'ini
        # SM3 shadow'a yonlendiriyordu (network write'a oncelik YOKTU). Bu
        # yuzden OP'ta (PDI aktif) DPRAM'e yapilan network write'lar bozuluyordu
        # (cift byte'lar SM3 shadow'a gidiyordu). PREOP'ta PDI pasif oldugu icin
        # calisiyordu. COZUM: network DPRAM write'ina ONCELIK ver; PDI write'i
        # sadece network write yokken yap.
        net_dpram_write = Signal()
        pdi_write       = Signal()
        # 2026-12-17 TESHIS: sim'de cakisma izleme icin disa acildi
        self.net_dpram_write = net_dpram_write
        self.pdi_write = pdi_write
        # 2026-12-17 DUZELTME (PDI byte 0 = 0 sorunu):
        # PDI, master'in frame'i sirasinda (logical_read_stb=1 / net write)
        # bellege erismeye calisinca bellek mux'u network'e oncelik verdigi
        # icin PDI'nin adresi DUSUYOR -> PDI yanlis veri okuyor (byte 0 = 0).
        # Sim kaniti: st=1 cnt=0 read_en=1 logical_read_stb=1 net_wr=1.
        # COZUM: net_busy -> PDI bu sure boyunca bekler (gercek ESC arbiter
        # davranisi: PDI network erisiminden sonra gelir).
        self.net_busy = Signal()
        self.comb += [
            self.net_busy.eq(self.logical_read_stb | self.phys_read_stb |
                             net_dpram_write),
        ]
        self.comb += [
            net_dpram_write.eq(net_write & (wr_addr13 >= ESC_DPRAM_START)),
            pdi_write.eq(sm.proc_write_en & sm.proc_data_valid &
                         sm.any_proc_sel),
        ]
        self.sync += [
            # S1 → S2
            bram_write_addr_s2.eq(
                Mux(net_dpram_write,
                    # Network write: SM shadow (SM2/SM3) veya fiziksel adres
                    Mux(sm.any_ecat_sel, sm.final_ecat_bram_addr, wr_addr13),
                    # PDI write: SM3 shadow; aksi halde fiziksel adres
                    Mux(pdi_write, sm.final_proc_bram_addr,
                        self.address_write))
            ),
            # PDI yazma da BRAM'e yazmali (SM3 TxPDO)
            wr_we_s2.eq(net_dpram_write | pdi_write),
            wr_dat_s2.eq(Mux(net_dpram_write,
                             Mux(self.logical_write_en,
                                 self.logical_data_write, self.data_write),
                             self.proc_data_in)),
            # S2 → S3
            bram_write_addr_s3.eq(bram_write_addr_s2),
            wr_we_s3.eq(wr_we_s2),
            wr_dat_s3.eq(wr_dat_s2),
        ]

        self.comb += [
            wr_port.adr.eq(bram_write_addr_s3),
            wr_port.we.eq(wr_we_s3),
            wr_port.dat_w.eq(wr_dat_s3),
        ]

        # ------------------------------------------------------------------
        # Okuma mux: BRAM olmayan dallari sync BRAM portuna hizala.
        # async_read=True:  her sey kombinasyonel.
        # async_read=False: BRAM olmayan dallari 1 cevrim geciktir.
        # ------------------------------------------------------------------
        # Okuma mux: BRAM olmayan dallari hizala.
        # bram_latency_2=True:  register + FMMU + SM'i 2 cevrim geciktir
        # bram_latency_2=False: kombinasyonel cikis (unit-test icin)
        # ------------------------------------------------------------------
        if not bram_latency_2:
            # sim-testte BRAM gecikmesi 1 -> veriyi hemen al
            regs_hit_q  = regs.hit
            regs_data_q = regs.data_read
            fmmu_sel_q  = in_window(self.address_read, fmmu_start, fmmu_end)
            fmmu_data_q = fmmu.reg_read_data
            sm_sel_q    = in_window(self.address_read, sm_start, sm_end)
            sm_data_q   = sm.ecat_reg_read_data
            bram_sel_q  = Signal(reset=1)
            self.sii_hit_q = sii_hit_q  = sii.hit
            self.sii_data_q = sii_data_q = sii.data_read
        else:
            # BRAM: bram_read_addr_reg (1) + rd_port sync (1) = 2 cevrim
            # regs/fmmu/sm address_read'ten kombinasyonel => IKI asama gerekli
            regs_hit_d1  = Signal();     regs_hit_q  = Signal()
            regs_data_d1 = Signal(8);    regs_data_q = Signal(8)
            fmmu_sel_d1  = Signal();     fmmu_sel_q  = Signal()
            fmmu_data_d1 = Signal(8);    fmmu_data_q = Signal(8)
            sm_sel_d1    = Signal();     sm_sel_q    = Signal()
            sm_data_d1   = Signal(8);    sm_data_q   = Signal(8)
            sii_hit_d1  = Signal();  self.sii_hit_q = sii_hit_q = Signal()
            sii_data_d1 = Signal(8); self.sii_data_q = sii_data_q = Signal(8)

            self.sync += [
                If(self.transfer,
                    # asama 1
                    regs_hit_d1.eq(regs.hit),
                    regs_data_d1.eq(regs.data_read),
                    fmmu_sel_d1.eq(in_window(self.address_read, fmmu_start, fmmu_end)),
                    fmmu_data_d1.eq(fmmu.reg_read_data),
                    sm_sel_d1.eq(in_window(self.address_read, sm_start, sm_end)),
                    sm_data_d1.eq(sm.ecat_reg_read_data),
                    sii_hit_d1.eq(sii.hit),
                    sii_data_d1.eq(sii.data_read),
                    # asama 2
                    regs_hit_q.eq(regs_hit_d1),
                    regs_data_q.eq(regs_data_d1),
                    fmmu_sel_q.eq(fmmu_sel_d1),
                    fmmu_data_q.eq(fmmu_data_d1),
                    sm_sel_q.eq(sm_sel_d1),
                    sm_data_q.eq(sm_data_d1),
                    sii_hit_q.eq(sii_hit_d1),
                    sii_data_q.eq(sii_data_d1),
                )
            ]


        self.comb += [
            self.data_read.eq(
                Mux(sii_hit_q,   sii_data_q,
                Mux(regs_hit_q,  regs_data_q,
                Mux(fmmu_sel_q,  fmmu_data_q,
                Mux(sm_sel_q,    sm_data_q,
                    rd_port.dat_r))))),
           self.logical_data_read.eq(rd_port.dat_r),
           # PDI: BRAM okuma verisi (RxPDO okumak icin)
           self.proc_data_out.eq(rd_port.dat_r),
           ]

        # Register'lar: baglanti
        self.comb += [
            regs.address_read.eq(self.address_read),
            regs.address_write.eq(self.address_write),
            regs.data_write.eq(self.data_write),
            regs.write_en.eq(self.write_en),
        ]
