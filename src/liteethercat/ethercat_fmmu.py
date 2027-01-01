#!/usr/bin/env python3
"""
EtherCAT ESC icin FMMU (Fieldbus Memory Management Unit).

FMMU yoneticisi EtherCAT bus'indaki mantiksal adresleri fiziksel
DPRAM alanindaki adreslerle eslestirir.

Kanal register haritasi (16 bayt, ETG.1000.4 Table 60):
  0x00-0x03 (4 bayt): Logical Start Address  (ornek 0x11000000)
  0x04-0x05 (2 bayt): Length                 (pencerenin bayt uzunlugu)
  0x06      (1 bayt):  Logical Start Bit      (genelde 0)
  0x07      (1 bayt):  Logical End Bit        (genelde 7)
  0x08-0x09 (2 bayt): Physical Start Address (DPRAM 0x1000-0x1FFF icinde)
  0x0A      (1 bayt):  Physical Start Bit
  0x0B      (1 bayt):  Type (bit0 = read, bit1 = write)
  0x0C      (1 bayt):  Activate (bit0 = kanal aktif)
  0x0D-0x0F (3 bayt): Reserved (donanimda 0 olarak okunur)

UYGULAMA SINIRI: sadece bayt eslestirme desteklenir
(start_bit == 0, end_bit == 7). Bayt icindeki tek tek bitlerin eslestirmesi
uygulanmadi; boyle bir yapilandirmada kanal
bit_mapping_unsupported kaldirir ve hit vermez.

PARSER FSM ICIN ARAYUZ:
  would_hit  - adres pencereye duser, FAZ HARIC. Datagram basligi fazinda
               bayt rotasini secmek icin sorgulanir.
  hit        - calisma erisim strobu, sadece veri fazinda.
  access_ok  - erisim basarili (hak var, adres DPRAM icinde). Bir cevrimlik
               strob; FSM veri fazi boyunca register'da biriktirir ve
               WKC'yi datagram basina bir kez artirir.
"""

from functools import reduce
from operator import add, or_

from migen import *

# =============================================================================
# ESC adres alani sabitleri
# =============================================================================
ESC_DPRAM_START = 0x1000
ESC_DPRAM_END   = 0x1FFF
ESC_MEM_BITS    = 13          # 0x0000-0x1FFF


class EtherCATFMMUManager(Module):
    """
    EtherCAT ESC icin parametrelenebilir FMMU yoneticisi.

    Kanal dizisi olusturur ve onlarin oncelikli arbitrasyonunu yapar.
    Tum ceviri cikislari KOMBINASYONEL (0 cevrim gecikme) — bu
    on-the-fly parser geregidir: adres, baytin PHY'den geldigi ayni cevrimde
    hazir olmali.
    """
    def __init__(self, start_addr=0x0600, size=0x0010, count=4):
        # ---------------------------------------------------------------------
        # Parametre dogrulama (uretim asamasinda koruma)
        # ---------------------------------------------------------------------
        if count < 2:
            raise ValueError(
                f"ESC yapilandirma hatasi: FMMU sayisi (EC_FMMU_COUNT = {count}) "
                f"EtherCAT spesifikasyonuna gore 2'den az olamaz!"
            )
        if size < 0x10:
            raise ValueError(
                f"ESC yapilandirma hatasi: FMMU kayit boyutu >= 16 bayt olmali "
                f"(alindi {size})!"
            )
        if start_addr % 0x10:
            raise ValueError(
                f"ESC yapilandirma hatasi: FMMU taban adresi {hex(start_addr)} "
                f"16 bayta hizali olmali!"
            )

        max_address = start_addr + (size * count)
        if max_address > 0x1000:
            raise ValueError(
                f"ESC yapilandirma hatasi: FMMU register'lari sinirlari asiyor "
                f"adres alani 0x0FFF (son adres: {hex(max_address - 1)})!"
            )

        self.start_addr = start_addr
        self.size       = size
        self.count      = count

        # ---------------------------------------------------------------------
        # Ceviri arayuzu (datagram parser tarafindan)
        # ---------------------------------------------------------------------
        self.logical_addr_in = Signal(32)
        self.data_phase      = Signal()
        self.cmd_read        = Signal()
        self.cmd_write       = Signal()

        # Bellek cikislari — kombinasyonel
        self.any_hit          = Signal()
        self.any_would_hit    = Signal()   # FSM icin erken rota tespiti
        self.final_phys_addr  = Signal(ESC_MEM_BITS)
        self.any_perm_error   = Signal()
        self.access_ok        = Signal()   # WKC artirimi icin isaret

        # Yapilandirma teshisi
        self.multi_hit_error  = Signal()   # >1 kanal cakisiyor: master hata yapti
        self.range_error      = Signal()   # ceviri DPRAM sinirini asti
        self.bit_mapping_unsupported = Signal()  # bit pencereli kanal aktif
        self.hit_channel      = Signal(max=max(count, 2))  # tetiklenen kanalin indeksi

        # ---------------------------------------------------------------------
        # Yapilandirma bus'i (master / yerel bus'tan yazma)
        # ---------------------------------------------------------------------
        self.reg_write_addr = Signal(16)
        self.reg_write_data = Signal(8)
        self.reg_write_en   = Signal()

        # Yapilandirma okuma (master FMMU'yu FPRD ile geri okur)
        self.reg_read_addr  = Signal(16)
        self.reg_read_data  = Signal(8)

        # ---------------------------------------------------------------------
        # Kanallarin olusturulmasi
        # ---------------------------------------------------------------------
        self.channels = []

        for idx in range(self.count):
            channel_base_addr = self.start_addr + (idx * self.size)
            ch = EtherCATFMMUChannel(base_register_address=channel_base_addr)
            self.channels.append(ch)
            self.submodules += ch

            self.comb += [
                ch.logical_addr_in.eq(self.logical_addr_in),
                ch.data_phase.eq(self.data_phase),
                ch.cmd_read.eq(self.cmd_read),
                ch.cmd_write.eq(self.cmd_write),
                ch.reg_write_addr.eq(self.reg_write_addr),
                ch.reg_write_data.eq(self.reg_write_data),
                ch.reg_write_en.eq(self.reg_write_en),
                ch.reg_read_addr.eq(self.reg_read_addr),
            ]

        # ---------------------------------------------------------------------
        # Oncelikli arbitrasyon (kanal 0 — en yuksek oncelik)
        # ---------------------------------------------------------------------
        # Onemli: If/Elif zinciri, bagimsiz If kumesi degil. Bagimsiz
        # If'ler tek comb blogunda SON kanala oncelik verir, bu da
        # pencere cakismasinda davranisi belirsiz yapar.
        #
        # access_ok arbitrasyon KAZANANINDAN alinir, tum kanallarin OR'u degil:
        # erisimi fiziksel olarak tek kanal karsilar, WKC de
        # tam olarak onun kontrollerinin sonucunu yansitmali.
        arbiter = If(self.channels[0].hit,
            self.any_hit.eq(1),
            self.final_phys_addr.eq(self.channels[0].physical_addr_out),
            self.any_perm_error.eq(self.channels[0].perm_error),
            self.range_error.eq(self.channels[0].range_error),
            self.access_ok.eq(self.channels[0].access_ok),
            self.hit_channel.eq(0),
        )
        for idx, ch in enumerate(self.channels[1:], start=1):
            arbiter = arbiter.Elif(ch.hit,
                self.any_hit.eq(1),
                self.final_phys_addr.eq(ch.physical_addr_out),
                self.any_perm_error.eq(ch.perm_error),
                self.range_error.eq(ch.range_error),
                self.access_ok.eq(ch.access_ok),
                self.hit_channel.eq(idx),
            )
        self.comb += arbiter

        # ---------------------------------------------------------------------
        # Isaretlerin toplanmasi
        # ---------------------------------------------------------------------
        # Pencere cakismasi tespiti: master iki FMMU'yu ayni mantiksal
        # adres. Ceviri bu durumda ENGELLENMEZ — oncelikli kanal
        # erisimi karsilar, digerleri arbitrasyonu kaybeder. Master
        # cakismaya izin vermemeli; bayrak AL Status Code ile teshis icin.
        hit_count = Signal(max=self.count + 1)
        self.comb += [
            hit_count.eq(reduce(add, [ch.hit for ch in self.channels])),
            self.multi_hit_error.eq(hit_count > 1),

            # would_hit basit OR ile toplanir: FSM icin dusme olgusu onemli
            self.any_would_hit.eq(
                reduce(or_, [ch.would_hit for ch in self.channels])
            ),

            # activate ile VE zorunlu: reset sonrasi tum register'lar
            # sifir, destek kosulu end_bit == 7 ister, bu yuzden pasif
            # kanallar aksi halde bayragi surekli kaldirirdi.
            self.bit_mapping_unsupported.eq(
                reduce(or_, [ch.bit_mapping_unsupported & ch.activate
                             for ch in self.channels])
            ),
        ]

        # ---------------------------------------------------------------------
        # Yapilandirma okuma mux'i
        # ---------------------------------------------------------------------
        self.comb += self.reg_read_data.eq(
            reduce(or_, [ch.reg_read_data for ch in self.channels])
        )


class EtherCATFMMUChannel(Module):
    """
    Tek FMMU kanali. Yapilandirma alaninda 16 bayt kaplar.

    Adres cevirisi — tamamen kombinasyonel. Sadece yapilandirma
    register'lari senkron kalir.
    """
    def __init__(self, base_register_address):
        if base_register_address % 0x10:
            raise ValueError(
                f"FMMU kanal taban adresi {hex(base_register_address)} "
                f"16 bayta hizali olmali!"
            )
        self.base_addr = base_register_address

        # ---------------------------------------------------------------------
        # Ceviri arayuzu
        # ---------------------------------------------------------------------
        self.logical_addr_in   = Signal(32)  # Datagram'dan mantiksal adres
        self.data_phase        = Signal()    # Parser FSM veri fazinda
        self.cmd_read          = Signal()    # LRD veya LRW
        self.cmd_write         = Signal()    # LWR veya LRW

        self.hit               = Signal()             # Veri fazinda erisim
        self.would_hit         = Signal()             # Faz haric dusme
        self.access_ok         = Signal()             # Erisim basarili -> WKC
        self.physical_addr_out = Signal(ESC_MEM_BITS) # Fiziksel DPRAM adresi
        self.perm_error        = Signal()             # Erisim hakki ihlali
        self.range_error       = Signal()             # DPRAM sinirini asma
        self.bit_mapping_unsupported = Signal()       # Yapilandirma bit penceresi istiyor

        # ---------------------------------------------------------------------
        # Yapilandirma register'lari
        # ---------------------------------------------------------------------
        self.logical_start_addr  = Signal(32)
        self.length              = Signal(16)
        self.logical_start_bit   = Signal(3)
        self.logical_end_bit     = Signal(3)
        self.physical_start_addr = Signal(ESC_MEM_BITS)
        self.physical_start_bit  = Signal(3)
        self.operation_type      = Signal(2)   # bit0 = read, bit1 = write
        self.activate            = Signal()

        # Yapilandirma bus'i
        self.reg_write_addr = Signal(16)
        self.reg_write_data = Signal(8)
        self.reg_write_en   = Signal()
        self.reg_read_addr  = Signal(16)
        self.reg_read_data  = Signal(8)

        # ---------------------------------------------------------------------
        # Yapilandirma yazma (senkron)
        # ---------------------------------------------------------------------
        def wr(offset):
            """FMMU kaydi icindeki ofsete gore yazma strobu."""
            return self.reg_write_en & (self.reg_write_addr == (self.base_addr + offset))

        for i in range(4):
            self.sync += If(wr(0x00 + i),
                self.logical_start_addr[i * 8:(i + 1) * 8].eq(self.reg_write_data)
            )
        for i in range(2):
            self.sync += If(wr(0x04 + i),
                self.length[i * 8:(i + 1) * 8].eq(self.reg_write_data)
            )

        # physical_start_addr — 13 bit: alt bayt tam, ust bayt sadece 5 bit
        self.sync += [
            If(wr(0x08), self.physical_start_addr[0:8].eq(self.reg_write_data)),
            If(wr(0x09), self.physical_start_addr[8:13].eq(self.reg_write_data[0:5])),
            If(wr(0x06), self.logical_start_bit.eq(self.reg_write_data[0:3])),
            If(wr(0x07), self.logical_end_bit.eq(self.reg_write_data[0:3])),
            If(wr(0x0A), self.physical_start_bit.eq(self.reg_write_data[0:3])),
            If(wr(0x0B), self.operation_type.eq(self.reg_write_data[0:2])),
            If(wr(0x0C), self.activate.eq(self.reg_write_data[0])),
        ]

        # ---------------------------------------------------------------------
        # Yapilandirma okuma (kombinasyonel)
        # ---------------------------------------------------------------------
        # base_addr 16'ya hizali, bu yuzden secici alt 4 bit,
        # pencereye dusmeyi cikarici olmadan ust bitlerle kontrol ederiz.
        addr_in_window = Signal()
        self.comb += addr_in_window.eq(
            self.reg_read_addr[4:16] == (self.base_addr >> 4)
        )
        self.comb += If(addr_in_window,
            Case(self.reg_read_addr[0:4], {
                0x0: self.reg_read_data.eq(self.logical_start_addr[0:8]),
                0x1: self.reg_read_data.eq(self.logical_start_addr[8:16]),
                0x2: self.reg_read_data.eq(self.logical_start_addr[16:24]),
                0x3: self.reg_read_data.eq(self.logical_start_addr[24:32]),
                0x4: self.reg_read_data.eq(self.length[0:8]),
                0x5: self.reg_read_data.eq(self.length[8:16]),
                0x6: self.reg_read_data.eq(self.logical_start_bit),
                0x7: self.reg_read_data.eq(self.logical_end_bit),
                0x8: self.reg_read_data.eq(self.physical_start_addr[0:8]),
                0x9: self.reg_read_data.eq(self.physical_start_addr[8:13]),
                0xA: self.reg_read_data.eq(self.physical_start_bit),
                0xB: self.reg_read_data.eq(self.operation_type),
                0xC: self.reg_read_data.eq(self.activate),
                "default": self.reg_read_data.eq(0),   # 0x0D-0x0F reserved
            })
        )

        # ---------------------------------------------------------------------
        # Adres cevirisi — KOMBINASYONEL
        # ---------------------------------------------------------------------
        window_end   = Signal(33)   # 33 bit: start(32) + length(16) tasma olmadan
        is_in_range  = Signal()
        offset       = Signal(16)
        phys_full    = Signal(ESC_MEM_BITS + 4)  # toplam tasmasi icin pay
        config_valid = Signal()

        # Bayt eslestirme: baslangic bit 0, bitis bit 7. Aksi halde yapilandirma desteklenmez.
        self.comb += self.bit_mapping_unsupported.eq(
            (self.logical_start_bit != 0) | (self.logical_end_bit != 7)
        )

        self.comb += [
            window_end.eq(self.logical_start_addr + self.length),

            # length == 0 kullanilmayan kanal demek (ETG: sifir uzunluklu pencere
            # gecersiz), bu yuzden dusme olmamali.
            is_in_range.eq(
                (self.length != 0) &
                (self.logical_addr_in >= self.logical_start_addr) &
                (self.logical_addr_in < window_end)
            ),

            offset.eq(self.logical_addr_in - self.logical_start_addr),
            phys_full.eq(self.physical_start_addr + offset),

            config_valid.eq(self.activate & ~self.bit_mapping_unsupported),

            # would_hit faza bagli degil: FSM onu baslik fazinda sorgular,
            # bayt rotasini onceden secmek icin (DPRAM veya ESC register'lari).
            self.would_hit.eq(config_valid & is_in_range),

            # hit — calisma erisim strobu: veri fazi + gercek islem
            self.hit.eq(self.would_hit & self.data_phase & (self.cmd_read | self.cmd_write)),

            self.physical_addr_out.eq(phys_full[0:ESC_MEM_BITS]),

            # Ceviri DPRAM sinirini asti — sessiz kirpma
            # bunu baska adrese yazmaya cevirirdi.
            self.range_error.eq(
                self.hit &
                ((phys_full > ESC_DPRAM_END) | (phys_full < ESC_DPRAM_START))
            ),
        ]

        # Erisim haklari. LRW icin cmd_read ve cmd_write AYNI ANDA aktif,
        # bu yuzden kontroller OR ile birlestirildi, iki bagimsiz If degil.
        #
        # 2026-12-10 KRITIK DUZELTME (kök neden #13): LRW'de (cmd_read & cmd_write)
        # FMMU op type'a gore SADECE ilgili yon islenir; violation OLMAZ.
        # ETG.1000.4: LRW'de write-only FMMU icin read kismi atlanir (violation
        # degil), read-only FMMU icin write kismi atlanir. perm_error SADECE tek
        # yonlu komutlarda (FPRD/FPWR/LRD/LWR) FMMU yanlis yondeyse olmali.
        # Eski kod: read_violation = cmd_read & ~op[0] -> LRW'de write-only FMMU'da
        # (op[0]=0) perm_error veriyordu -> access_ok=0 -> WKC=0 -> lcec slave'i
        # goremiyordu. Simdi: LRW'de violation yok.
        read_violation  = Signal()
        write_violation = Signal()
        self.comb += [
            read_violation.eq(self.cmd_read & ~self.cmd_write & ~self.operation_type[0]),
            write_violation.eq(self.cmd_write & ~self.cmd_read & ~self.operation_type[1]),
            self.perm_error.eq(self.hit & (read_violation | write_violation)),

            # Basarili erisim: pencereye dustu, hak var, adres DPRAM icinde.
            # ONEMLI: bu erisim cevrimi strobu. WKC bir kez artirilir
            # datagram basina, bu yuzden FSM isareti register'da biriktirmeli
            # tum veri fazi boyunca, access_ok'yu bayt bayt toplamak degil.
            self.access_ok.eq(self.hit & ~self.perm_error & ~self.range_error),
        ]

