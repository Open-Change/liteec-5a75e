#!/usr/bin/env python3
"""FcsReplacer — streaming FCS (CRC32) yeniden hesaplama (2026-12-15).

ONCEKI SURUM (Memory tabanli, 256x8 LUT RAM + cikis mux'u) donanimda
YANLIS FCS uretiyordu (RTL sim'de dogru, hw'de bozuk; PASS_THROUGH calisiyor,
mux/write FAIL). Kok neden bulunamadi.

BU SURUM LUT RAM ve MUX KULLANMAZ:
  - 4 byte'lik gecikme hatti (sadece FF'ler).
  - CRC32, CIKIS byte'lari uzerinden hesaplanir (FF -> XOR agaci -> FF).
  - Frame'in son 4 byte'i (eski FCS) gecikme hattinda kalir ve atilir;
    yerine hesaplanan 4 CRC byte'i (LSB first) cikarilir.

Akis (N byte giris, N byte cikis):
  FILL    : ilk 4 byte gecikme hattina alinir (cikis yok).
  RUN     : her giris byte'inda en eski byte cikar (d0), yenisi kaydirilir.
            CRC cikis byte'i (d0) uzerinden ilerler.
            Giris 'last' geldiginde: d0 cikar, crc_pkt yakalanir -> CRC_OUT.
  CRC_OUT : 4 CRC byte'i (LSB first) cikar, sonuncusunda last=1.

PASS_THROUGH=1: FCS degistirilmez (teshis; gecikme hatti yine calisir).
"""
from migen import *
from litex.soc.interconnect import stream
from liteeth.mac.crc import LiteEthMACCRC32
import os

PASS_THROUGH = os.environ.get("FCS_PASS_THROUGH", "0") == "1"
# 2026-12-15 TESHIS: HARDCODE_FCS=1 -> crc_pkt yerine sabit FCS byte'lari (FCS_HARDCODE_HEX).
HARDCODE_FCS = os.environ.get("FCS_HARDCODE", "0") == "1"
_hc = os.environ.get("FCS_HARDCODE_HEX", "bc6ea788")
HARDCODE_BYTES = [int(_hc[i:i+2], 16) for i in (0, 2, 4, 6)]


class FcsReplacer(Module):
    def __init__(self, layout, depth=256):
        self.sink   = sink   = stream.Endpoint(layout)
        self.source = source = stream.Endpoint(layout)

        # 4-byte gecikme hatti: d[0] en eski (ilk cikacak), d[3] en yeni
        d = [Signal(8) for _ in range(4)]
        # 2026-12-16: FCS byte'lari icin AYRI register (d[0..3]'u ezmek yerine).
        # Hipotez: d[0..3]'u sink.last'ta sabit/CRC ile ezmek donanimda calismiyor
        # (PASS_THROUGH calisiyor, HARDCODE/CRC FAIL). Ayri register + CRC_OUT'ta
        # mux ile d[0..3] yolu PASS_THROUGH ile ayni kalir.
        fcs_val = [Signal(8) for _ in range(4)]
        fill_cnt = Signal(2)      # FILL'de alinan byte sayisi (0..3)
        crc_pkt  = Signal(32)
        out_idx  = Signal(2)

        # CRC32 motoru: veri = cikis byte'i (d[0]), her byte tam gecerli
        self.submodules.crc = crc = LiteEthMACCRC32(8)
        self.comb += [
            crc.data.eq(d[0]),
            crc.be.eq(1),
        ]

        # Debug/uyum sinyalleri (ethercat_soc.py ANALYZER=1 icin)
        self.frame_len     = Signal(8)
        self.rd_cnt        = Signal(8)
        self.crc_pkt       = crc_pkt
        self.dbg_frame_len = Signal(8)
        self.dbg_rd_cnt    = Signal(8)
        self.dbg_idx       = Signal(8)
        self.dbg_crc_byte  = Signal(8)

        # 2026-12-17 TESHIS: donanimda CRC/fcs_val degerlerini ESC register
        # uzerinden (BRD 0x0F00+) okumak icin. PASS_THROUGH=1 iken de calisir
        # (CRC motoru ve fcs_val yuklemesi her modda calisir).
        self.dbg_crc    = Signal(32)   # sink.last anindaki crc.value
        self.dbg_fcs    = Signal(32)   # fcs_val[0..3] (CRC_OUT'ta cikacak byte'lar)
        self.dbg_frames = Signal(16)   # islenen frame sayisi (sink.last)
        self.dbg_bytes  = Signal(16)   # RUN'da cikan byte sayisi
        self.dbg_in     = Signal(16)   # sink'ten alinan toplam byte (FILL+RUN)
        self.dbg_out    = Signal(16)   # source'a verilen toplam byte (RUN+CRC_OUT)

        if HARDCODE_FCS:
            HARDCODE_VAL = Cat(Constant(HARDCODE_BYTES[0], 8), Constant(HARDCODE_BYTES[1], 8),
                               Constant(HARDCODE_BYTES[2], 8), Constant(HARDCODE_BYTES[3], 8))
        else:
            HARDCODE_VAL = crc.value

        fsm = FSM(reset_state="PREAMBLE")
        self.submodules.fsm = fsm

        # 2026-12-17 KOK NEDEN DUZELTMESI: liteeth RGMII PHY preamble'i
        # SOYMUYOR -> ESC'ye ve FcsReplacer'a 8 byte preamble (7x55 + D5)
        # + frame geliyor (72 byte). Eski kod preamble'i frame'in parcasi
        # saniyordu -> CRC yanlis (preamble dahil) ve FCS konumu kaymis.
        # Cozum: PREAMBLE state'inde preamble'i oldugu gibi gecir, 0xD5
        # gorunce FILL'e gec (CRC sadece frame uzerinden hesaplanir).
        pre_cnt = Signal(4)

        # 2026-12-17 TESHIS: toplam giris/cikis byte sayaclari
        self.sync += [
            If(sink.valid & sink.ready,   self.dbg_in.eq(self.dbg_in + 1)),
            If(source.valid & source.ready, self.dbg_out.eq(self.dbg_out + 1)),
        ]

        # ------------------------------------------------------------------
        # PREAMBLE: preamble'i (7x55 + D5) oldugu gibi gecir, sonra FILL.
        # Preamble yoksa (ilk byte 0x55 degil) dogrudan FILL'e gec.
        # ------------------------------------------------------------------
        fsm.act("PREAMBLE",
            sink.ready.eq(source.ready),
            source.valid.eq(sink.valid),
            source.data.eq(sink.data),
            source.last.eq(0),
            source.last_be.eq(1),
            If(sink.valid & source.ready,
                NextValue(pre_cnt, pre_cnt + 1),
                If((sink.data == 0xD5) | (pre_cnt == 15),
                    NextValue(pre_cnt, 0),
                    NextState("FILL"),
                ),
            ),
        )

        # ------------------------------------------------------------------
        # FILL: ilk 4 byte'i gecikme hattina al (cikis yok)
        # ------------------------------------------------------------------
        fsm.act("FILL",
            sink.ready.eq(1),
            crc.reset.eq(1),
            If(sink.valid,
                NextValue(d[0], d[1]),
                NextValue(d[1], d[2]),
                NextValue(d[2], d[3]),
                NextValue(d[3], sink.data),
                If(fill_cnt == 3,
                    NextValue(fill_cnt, 0),
                    NextState("RUN"),
                ).Else(
                    NextValue(fill_cnt, fill_cnt + 1),
                ),
            ),
        )

        # ------------------------------------------------------------------
        # RUN: d[0] cikar, yeni byte kaydirilir, CRC d[0] uzerinden ilerler
        # ------------------------------------------------------------------
        fsm.act("RUN",
            source.valid.eq(sink.valid),
            source.data.eq(d[0]),
            source.first.eq(0),
            source.last.eq(0),
            source.last_be.eq(1),
            sink.ready.eq(source.ready),
            crc.ce.eq(sink.valid & source.ready),
            If(sink.valid & source.ready,
                NextValue(d[0], d[1]),
                NextValue(d[1], d[2]),
                NextValue(d[2], d[3]),
                NextValue(d[3], sink.data),
                NextValue(self.dbg_bytes, self.dbg_bytes + 1),
                If(sink.last,
                    NextValue(self.dbg_crc, crc.value),
                    NextValue(self.dbg_frames, self.dbg_frames + 1),
                    # d[0] bu cevrimde cikti; crc.value = tum cikis byte'lari
                    # (dahil d[0]) uzerinden CRC. Son 4 byte (eski FCS) hatta
                    # kaldi ve atilacak.
                    # 2026-12-16: CRC byte'larini AYRI fcs_val[0..3] register'ina
                    # yukle (d[0..3]'u EZME). Boylece d[0..3] yolu PASS_THROUGH
                    # ile birebir ayni kalir.
                    NextValue(crc_pkt, HARDCODE_VAL if HARDCODE_FCS else crc.value),
                    NextValue(fcs_val[0], (HARDCODE_VAL if HARDCODE_FCS else crc.value)[0:8]),
                    NextValue(fcs_val[1], (HARDCODE_VAL if HARDCODE_FCS else crc.value)[8:16]),
                    NextValue(fcs_val[2], (HARDCODE_VAL if HARDCODE_FCS else crc.value)[16:24]),
                    NextValue(fcs_val[3], (HARDCODE_VAL if HARDCODE_FCS else crc.value)[24:32]),
                    NextValue(out_idx, 0),
                    NextState("CRC_OUT"),
                ),
            ),
        )

        # ------------------------------------------------------------------
        # CRC_OUT: 4 CRC byte'i (LSB first) cikar
        # ------------------------------------------------------------------
        # 2026-12-16: PASS_THROUGH -> hattaki eski FCS (d[0..3]).
        # Normal mod -> ayri fcs_val[0..3] register'i (d[0..3] EZILMEZ).
        if PASS_THROUGH:
            out_data = Mux(out_idx == 0, d[0],
                       Mux(out_idx == 1, d[1],
                       Mux(out_idx == 2, d[2], d[3])))
        else:
            out_data = Mux(out_idx == 0, fcs_val[0],
                       Mux(out_idx == 1, fcs_val[1],
                       Mux(out_idx == 2, fcs_val[2], fcs_val[3])))

        # 2026-12-17 TESHIS: fcs_val[0..3] (CRC_OUT'ta cikacak byte'lar)
        self.comb += self.dbg_fcs.eq(Cat(fcs_val[0], fcs_val[1], fcs_val[2], fcs_val[3]))

        fsm.act("CRC_OUT",
            source.valid.eq(1),
            source.data.eq(out_data),
            source.last.eq(out_idx == 3),
            source.last_be.eq(1),
            If(source.ready,
                If(out_idx == 3,
                    NextValue(out_idx, 0),
                    NextState("PREAMBLE"),
                ).Else(
                    NextValue(out_idx, out_idx + 1),
                ),
            ),
        )
