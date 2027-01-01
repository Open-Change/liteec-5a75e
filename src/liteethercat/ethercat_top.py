#!/usr/bin/env python3
from migen import *
from ethercat_const import *
from ethercat_pu import EtherCATSlavePU
from ethercat_memory import ESCMemory
from ethercat_pdi import ProcessDataInterface


class EtherCATSlave(Module):
    def __init__(self, async_read=False,
                 stepgen_dirsetup_ns=10000, stepgen_dirhold_ns=10000,
                 stepgen_steplen_ns=5000, stepgen_stepspace_ns=5000):
        self.submodules.pu  = pu  = EtherCATSlavePU(read_latency=2)
        self.submodules.mem = mem = ESCMemory(bram_latency_2=True)

        # ------------------------------------------------------------------
        # PDI: BRAM tabanli process data islemcisi
        # RxPDO (SM2, 0x1100) okur -> isler -> TxPDO (SM3, 0x1180) yazar
        # ------------------------------------------------------------------
        # 2026-12-23 DUZELTME: pdo_size 64 -> 42.
        # 2026-12-26: pwm_invert (RxPDO offset 42) eklendi -> pdo_size 42 -> 43.
        # IgH master SM2/SM3 Length register'ini slave config'teki PDO
        # entry toplamindan yazar (HEDEF v2: 16 RX + 11 TX = 42+42 byte).
        # SM3 Length=42 iken PDI 64 byte yazmaya calisinca cnt=42..63
        # araliginda proc_inside_buffer=0 oluyor; proc_last_data_byte
        # (cnt==63) hic tetiklenmedigi icin 3-buffer rotasyonu olmuyor ve
        # master hep bos buffer okuyordu (TxPDO hep 0x00, op-state=0).
        # PDI artik 42 byte yazip cnt==41'de rotasyonu tetikler.
        # 2026-12-23 EKLEME: gercek stepgen + sanal encoder (StepGenAxis).
        # Zamanlama parametreleri (ns) ethercat.ini [JOINT_x] degerleriyle
        # ayni varsayilanlarla verilir (DIRSETUP/DIRHOLD/STEPLEN/STEPSPACE).
        self.submodules.pdi = pdi = ProcessDataInterface(
            sm2_addr=0x1100, sm3_addr=0x1180, pdo_size=43, tx_size=42,
            sys_clk_freq=20e6,
            dirsetup_ns=stepgen_dirsetup_ns,
            dirhold_ns=stepgen_dirhold_ns,
            steplen_ns=stepgen_steplen_ns,
            stepspace_ns=stepgen_stepspace_ns)

        self.comb += [
            # PDI kontrol -> memory -> SM manager
            mem.proc_addr.eq(pdi.proc_addr),
            mem.proc_read_en.eq(pdi.proc_read_en),
            mem.proc_write_en.eq(pdi.proc_write_en),
            mem.proc_data_valid.eq(pdi.proc_data_valid),
            mem.proc_last_data_byte.eq(pdi.proc_last_data_byte),
            # 2026-12-17 DUZELTME (SM3 3-buffer rotasyon yarisi):
            # PDI, SM3'te okunmamis veri varken veya master okurken yeni tur
            # baslatmaz (gercek EtherCAT "buffer full" davranisi).
            pdi.busy.eq(mem.sm.channels[3].pdi_busy),
            # 2026-12-17 DUZELTME (PDI byte 0 = 0): network erisimi varken
            # PDI bellege erismez (adres dusmesini onler).
            pdi.net_busy.eq(mem.net_busy),
            # 2026-12-24 EKLEME (Seviye 8 - FPGA watchdog failsafe):
            # SM3 (TxPDO) kanalinin master okuma strobu. PDI bu strobu
            # wd_timeout_ms icinde gormezse cikislari guvenli duruma alir.
            pdi.master_read.eq(mem.sm.channels[3].ecat_read_active),
            # PDI veri yolu
            pdi.proc_data_in.eq(mem.proc_data_out),   # BRAM -> PDI
            mem.proc_data_in.eq(pdi.proc_data_out),   # PDI -> BRAM
        ]

        self.comb += [
            mem.address_read.eq(pu.mem_address_read),
            pu.mem_data_read.eq(mem.data_read),
            mem.address_write.eq(pu.mem_address_write),
            mem.data_write.eq(pu.mem_data_write),
            mem.write_en.eq(pu.mem_write_en),

            mem.logical_address_read.eq(pu.mem_logical_address_read),
            pu.mem_logical_data_read.eq(mem.logical_data_read),
            mem.logical_address_write.eq(pu.mem_logical_address_write),
            mem.logical_data_write.eq(pu.mem_logical_data_write),
            mem.logical_write_en.eq(pu.mem_logical_write_en),

            mem.data_phase.eq(pu.mem_data_phase),
            mem.phys_read_stb.eq(pu.mem_phys_read_stb),
            mem.logical_read_stb.eq(pu.mem_logical_read_stb),
            mem.last_data_byte.eq(pu.mem_last_data_byte),
            pu.mem_logical_would_hit.eq(mem.logical_would_hit),
            pu.mem_logical_early_would_hit.eq(mem.logical_early_would_hit),
            pu.mem_logical_access_ok.eq(mem.logical_access_ok),
            pu.station_alias.eq(mem.station_alias_out),
            pu.alias_enable.eq(mem.alias_enable_out),
            # fp_address kayitlardan gelir
            pu.fp_address.eq(mem.fp_address_out),
            mem.transfer.eq(pu.transfer)
        ]

        self.sink = pu.sink
        self.source = pu.source
        self.fp_address = pu.fp_address
        self.wkc = pu.wkc
        self.ethercat_count = pu.ethercat_count
        self.datagram_count = pu.datagram_count
        self.sm_irq = mem.sm_irq
        self.dbg_in_bytes  = pu.dbg_in_bytes
        self.dbg_out_bytes = pu.dbg_out_bytes
        self.dbg_cap       = pu.dbg_cap


if __name__ == "__main__":
    from migen.fhdl import verilog
    slave = EtherCATSlave()
    print(verilog.convert(slave, ios={
        slave.sink.valid, slave.sink.ready, slave.sink.data, slave.sink.last,
        slave.source.valid, slave.source.ready, slave.source.data,
        slave.source.last,
        slave.fp_address, slave.wkc, slave.ethercat_count, slave.sm_irq,
    }))
