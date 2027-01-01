#!/usr/bin/env python3
"""
SII (Slave Information Interface) / EEPROM emulation for ESC.

Register'lar 0x0500-0x050F (ETG.1000.4, bolum 6.4).

SII Control/Status haritasi (0x0502-0x0503, 16 bit):
  bit  0 : Write Access         (RW)
  bit  5 : EEPROM emulasyonu    (RO, bizde =1)
  bit  6 : Okuma boyutu  0=4 bayt / 1=8 bayt   (RW)
  bit  7 : Address algorithm    (RW)
  bit  8 : Okuma islemi         (komut, self-clearing)
  bit  9 : Yazma islemi         (komut, self-clearing)
  bit 10 : Reload islemi        (komut, self-clearing)
  bit 11 : Checksum Error       (RO)
  bit 12 : Device Info Error    (RO)
  bit 13 : Command Error        (RO)
  bit 14 : Write Error          (RO)
  bit 15 : Busy                 (RO)   <-- master BU biti pollar

Master'in okuma protokolu:
  1. FPWR 0x0504 <- kelime adresi (4 bayt)
  2. FPWR 0x0502 <- 0x0100 (bit 8 = Read)
  3. FPRD 0x0502 -> bit 15 (Busy) 0 olana kadar bekle
  4. FPRD 0x0508 -> 4 veya 8 bayt veri

Register okumasi tamamen kombinasyonel (ESCRegisterFile'daki gibi).
Ic getirme FSM'i transferden bagimsiz, sys-clock temposunda calisir.
"""

from migen import *


class SIIInterface(Module):
    def __init__(self, eeprom_words=None, addr_width=13):
        if eeprom_words is None:
            # Parametre verilmediyse: dosyadan yuklemeyi dene, yoksa bos EEPROM.
            import os as _os
            _sii_path = "./siitool/examples/colorlight4fmmu.bin"
            if _os.path.exists(_sii_path):
                eeprom_words = load_sii_bin(_sii_path)
            else:
                eeprom_words = [0xFFFF] * 16
        # NOT: eeprom_words parametresi verilmisse ONU kullan (ezme!).
        # derinligi 2'nin kuvvetine yukari yuvarla
        depth = 1
        while depth < len(eeprom_words):
            depth <<= 1
        eeprom_words = list(eeprom_words) + [0xFFFF] * (depth - len(eeprom_words))
        self.eeprom_depth = depth
        aw = log2_int(depth)
        print (f'SII address width:{aw} bits, total {len(eeprom_words)} bytes')
        #aw = 8
        # ------------------------------------------------------------------
        # Register arayuzu (ESCRegisterFile gibi)
        # ------------------------------------------------------------------
        self.address_read  = Signal(addr_width)
        self.data_read     = Signal(8)
        self.hit           = Signal()

        self.address_write = Signal(addr_width)
        self.data_write    = Signal(8)
        self.write_en      = Signal()

        # ------------------------------------------------------------------
        # EEPROM ROM: 16-bit kelimeler, okuma gecikmesi 1 cevrim
        # ------------------------------------------------------------------
        self.mem      = Memory(16, depth, init=eeprom_words)
        self.mem_port = self.mem.get_port()
        self.specials += self.mem, self.mem_port

        self.dgram_end = Signal()

        cmd_pending_read   = Signal()
        cmd_pending_write  = Signal()
        cmd_pending_reload = Signal()

        # ------------------------------------------------------------------
        # Durum
        # ------------------------------------------------------------------
        cfg_write_access = Signal()               # 0x0502 bit0
        cfg_read_size    = Signal()               # 0x0502 bit6  (0 = 4 bayt)
        cfg_addr_algo    = Signal(reset=1)        # 0x0502 bit7  (1 = 2-bayt adresleme)

        err_checksum     = Signal()               # bit11
        err_device_info  = Signal()               # bit12
        err_command      = Signal()               # bit13
        err_write        = Signal()               # bit14
        self.busy = busy = Signal()               # bit15

        self.config      = Signal(16)             # 0x0500-0x0501 (PDI erisimi, kullanmiyoruz)
        self.eeprom_addr = Signal(32)             # 0x0504-0x0507
        self.data_buffer = Signal(64)             # 0x0508-0x050F

        self.start_read   = start_read =  Signal()
        self.start_write  = start_write = Signal()
        self.start_reload = start_reload = Signal()

        self.word_idx  = word_idx = Signal(2)
        self.n_words   = n_words = Signal(3)                     # okuma boyutuna gore 2 veya 4

        self.comb += n_words.eq(Mux(cfg_read_size, 4, 2))  # her zaman 4 kelime ver
        # ------------------------------------------------------------------
        # Okuma icin status kelimesi olustur
        # ------------------------------------------------------------------
        sii_status = Signal(16)
        self.comb += [
            sii_status[0].eq(cfg_write_access),
            sii_status[5].eq(1),                  # EEPROM emulation
            sii_status[6].eq(cfg_read_size),
            sii_status[7].eq(cfg_addr_algo),
            # bit 8-10 (komutlar) 0 olarak okunur — self-clearing
            sii_status[11].eq(err_checksum),
            sii_status[12].eq(err_device_info),
            sii_status[13].eq(err_command),
            sii_status[14].eq(err_write),
            sii_status[15].eq(busy),
        ]

        # ------------------------------------------------------------------
        # Adres cozucu: 0x0500-0x050F bize ait
        # ------------------------------------------------------------------
        self.comb += self.hit.eq(
            (self.address_read >= 0x0500) & (self.address_read <= 0x050F)
        )

        # ------------------------------------------------------------------
        # Register'larin kombinasyonel okunmasi
        # ------------------------------------------------------------------
        self.comb += Case(self.address_read, {
            0x0500: self.data_read.eq(self.config[0:8]),
            0x0501: self.data_read.eq(self.config[8:16]),
            0x0502: self.data_read.eq(sii_status[0:8]),
            0x0503: self.data_read.eq(sii_status[8:16]),
            0x0504: self.data_read.eq(self.eeprom_addr[0:8]),
            0x0505: self.data_read.eq(self.eeprom_addr[8:16]),
            0x0506: self.data_read.eq(self.eeprom_addr[16:24]),
            0x0507: self.data_read.eq(self.eeprom_addr[24:32]),
            0x0508: self.data_read.eq(self.data_buffer[0:8]),
            0x0509: self.data_read.eq(self.data_buffer[8:16]),
            0x050A: self.data_read.eq(self.data_buffer[16:24]),
            0x050B: self.data_read.eq(self.data_buffer[24:32]),
            0x050C: self.data_read.eq(self.data_buffer[32:40]),
            0x050D: self.data_read.eq(self.data_buffer[40:48]),
            0x050E: self.data_read.eq(self.data_buffer[48:56]),
            0x050F: self.data_read.eq(self.data_buffer[56:64]),
            "default": self.data_read.eq(0x00),
        })
        self.dgram_end_d = dgram_end_d = Signal()
        # ------------------------------------------------------------------
        # Register yazma
        # ------------------------------------------------------------------
        self.sync += [
            start_read.eq(0),
            start_write.eq(0),
            start_reload.eq(0),
            dgram_end_d.eq(self.dgram_end),
            If(self.write_en,
                Case(self.address_write, {
                    0x0500: self.config[0:8].eq(self.data_write),
                    0x0501: self.config[8:16].eq(self.data_write),

                    # control alt bayti: yapilandirma bitleri
                    0x0502: [
                        cfg_write_access.eq(self.data_write[0]),
                        cfg_read_size.eq(self.data_write[6]),
                        cfg_addr_algo.eq(self.data_write[7]),
                    ],

                    # control ust bayti: KOMUTLAR (kelimenin bit 8,9,10)
                    0x0503: [
                        If(~busy,
                            If(self.data_write[0], cmd_pending_read.eq(1)),    # bit8  Read
                            If(self.data_write[1], cmd_pending_write.eq(1)),   # bit9  Write
                            If(self.data_write[2], cmd_pending_reload.eq(1)),  # bit10 Reload
                        )
                    ],

                    0x0504: self.eeprom_addr[0:8].eq(self.data_write),
                    0x0505: self.eeprom_addr[8:16].eq(self.data_write),
                    0x0506: self.eeprom_addr[16:24].eq(self.data_write),
                    0x0507: self.eeprom_addr[24:32].eq(self.data_write),
                })
            ),
            # sadece tum datagram yazildiginda baslat —
            # bu ana kadar eeprom_addr zaten guncel

            If(self.dgram_end_d,
                If(cmd_pending_read,   start_read.eq(1)),
                If(cmd_pending_write,  start_write.eq(1)),
                If(cmd_pending_reload, start_reload.eq(1)),
                cmd_pending_read.eq(0),
                cmd_pending_write.eq(0),
                cmd_pending_reload.eq(0),
            ),
        ]

        # ------------------------------------------------------------------
        # ROM adresi: taban + mevcut kelime indeksi
        # ------------------------------------------------------------------
        self.comb += self.mem_port.adr.eq(
            (self.eeprom_addr[0:aw] + word_idx)[0:aw]
        )
        self.base_addr = base_addr = Signal(aw)
        self.comb += self.mem_port.adr.eq(base_addr + word_idx)
        # ------------------------------------------------------------------
        # Getirme FSM'i: 4 kelime, bellek gecikmesi 1 cevrim
        #   SETUP   — adres kombinasyonel kuruldu
        #   CAPTURE — dat_r gecerli, data_buffer'a kaydir
        # Sira: ilk kelime [0:16]'da, son kelime [48:64]'te olur.
        # ------------------------------------------------------------------
        self.submodules.fsm = fsm = FSM(reset_state="IDLE")

        fsm.act("IDLE",
            If(start_read,
                NextValue(busy, 1),
                NextValue(word_idx, 0),
                NextValue(base_addr, self.eeprom_addr[0:aw]),  # <- burada sabitle
                NextValue(err_command, 0),
                NextState("SETUP"),
            ).Elif(start_write | start_reload,
                # EEPROM salt-okunur: hemen bitir, yazma hatasi olmadan
                NextValue(busy, 0),
                NextValue(err_write, start_write),
            )
        )
        self.comb += self.mem_port.adr.eq(base_addr + word_idx)

        fsm.act("SETUP",
            NextState("CAPTURE")
        )

        #fsm.act("CAPTURE",
        #    NextValue(self.data_buffer,
        #              Cat(self.data_buffer[16:64], self.mem_port.dat_r)),
        #    If(word_idx == (n_words - 1),
        #        NextValue(busy, 0),
        #        NextState("IDLE"),
        #    ).Else(
        #        NextValue(word_idx, word_idx + 1),
        #        NextState("SETUP"),
        #    )
        #)

        fsm.act("CAPTURE",
            # dat_r mevcut word_idx icin gecerli
            Case(word_idx, {
                0: NextValue(self.data_buffer[0:16],  self.mem_port.dat_r),
                1: NextValue(self.data_buffer[16:32], self.mem_port.dat_r),
                2: NextValue(self.data_buffer[32:48], self.mem_port.dat_r),
                3: NextValue(self.data_buffer[48:64], self.mem_port.dat_r),
            }),
            #NextValue(self.data_buffer, Cat(self.data_buffer[16:64], self.mem_port.dat_r)),
            If(word_idx == (n_words - 1),
                NextValue(busy, 0),
                NextState("IDLE"),
            ).Else(
                NextValue(word_idx, word_idx + 1),
                NextState("SETUP"),   # yeni word_idx -> yeni adr -> tekrar bir cevrim bekle
            )
        )




# ----------------------------------------------------------------------
# Yardimci: siitool .bin dosyasini 16-bit kelime listesine yukle
# ----------------------------------------------------------------------
def load_sii_bin(path):
    import struct
    data = open(path, "rb").read()
    if len(data) % 2:
        data += b"\xff"
    return list(struct.unpack("<%dH" % (len(data) // 2), data))


if __name__ == "__main__":
    from migen.fhdl import verilog
    from litex.soc.integration.common import get_mem_data
    #eeprom_words = get_mem_data(
    #    "./siitool/examples/colorlight4fmmu.bin",
    #    data_width = 32,          # SII — 16-bit kelimeler
    #    endianness = "little",    # little-endian, spesifikasyondaki gibi
    #)
    eeprom_words = load_sii_bin("./siitool/examples/colorlight4fmmu.bin")
    sii = SIIInterface(eeprom_words)
    #print(verilog.convert(sii, ios={
    #    sii.address_read, sii.data_read, sii.hit,
    #    sii.address_write, sii.data_write, sii.write_en,
    #}))
