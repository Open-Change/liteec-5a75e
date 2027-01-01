#!/usr/bin/env python3
"""
Tam simetrik EtherCAT Data Link Layer Router, matris anahtarlamali.
Colorlight 5A-75E (Lattice ECP5) icin gelistirildi.
"""

from migen import *
from litex.soc.interconnect import stream
from liteeth.common import eth_phy_description
from fcs_replacer import FcsReplacer
from migen.genlib.resetsync import AsyncResetSynchronizer
from packet_cdc import PacketCDC
import os

# 2026-12-14: CDC_STREAM=1 -> PacketCDC (store-and-forward) yerine
# stream.ClockDomainCrossing (streaming, referans proje romanetz/liteethercat
# gibi) kullan. Referans proje bu yapiyla PREOP'a ulasiyor.
CDC_STREAM = os.environ.get("CDC_STREAM", "0") == "1"



class EtherCATLoopbackRouter(Module):
    """
    EtherCAT frame'lerinin matris router'i.
    Ic topolojiyi canli portlara gore otomatik yeniden yapilandirir.
    """
    def __init__(self, phy0, phy1, esc_slave, raw_loopback=False, direct_loopback=False, fifo_depth=64, esc_bypass=False, tx_no_sf=False, fcs_none=False):
        # Donanim link durumu giris sinyalleri
        self.link0 = Signal()
        self.link1 = Signal()

        # raw_loopback=True: ESC'yi tamamen atla, her iki PHY'de ham
        # loopback yap (PHY0 RX->PHY0 TX, PHY1 RX->PHY1 TX). Bu, RGMII
        # RX/TX veri yolunun ve kablonun hangi PHY'de oldugunun
        # teshisi icin kullanilir.
        self.raw_loopback = raw_loopback
        # esc_bypass=True: ESC'yi atla ama mux/demux routing'i KORU.
        # Boylece sorunun ESC'te mi yoksa mux/demux'ta mi oldugu izole edilir.
        self.esc_bypass = esc_bypass
        self.tx_no_sf = tx_no_sf
        # fcs_none=True: FcsReplacer'i TAMAMEN atla, esc_slave.source -> esc_out_demux.sink
        # dogrudan. Referans proje (romanetz/liteethercat) boyle yapiyor ve INIT'e ulasiyor.
        # IgH master'in NIC'i FCS dogrulamiyorsa (veya PHY hallediyorsa) bu yeterli.
        self.fcs_none = fcs_none
        # direct_loopback=True: CDC FIFO'lari da atla, phy.source -> phy.sink
        # dogrudan (eth_rx == eth_tx ayni clock). CDC FIFO'yu izole eder.
        self.direct_loopback = direct_loopback
        # fifo_depth: CDC FIFO derinligi. 1000M'de eth_rx=125MHz -> sys=25MHz
        # oran uyumsuzlugu icin 256 gerekir (100-byte frame icin ~80 byte birikir).
        self.fifo_depth = fifo_depth

        # Dongu durumu
        self.loop0_closed = Signal()
        self.loop1_closed = Signal()

        # Paket sayaclari (sys domain'inde istatistik)
        self.frames_p0_rx  = Signal(32)
        self.frames_p1_rx  = Signal(32)
        self.frames_p0_tx  = Signal(32)
        self.frames_p1_tx  = Signal(32)

        layout = eth_phy_description(8)

        route_raw     = Signal()   # 1 = PHY1 upstream (yukari akis)
        route_sel     = Signal()
        frame_active  = Signal()

        self.comb += route_raw.eq(~self.link0 & self.link1)

        self.sync += [
            # frame'in ESC'ten gecip gecmedigini izle
            If(esc_slave.sink.valid & esc_slave.sink.ready,
                frame_active.eq(~esc_slave.sink.last)
            ),
            # topolojiyi sadece ucta frame yokken degistir
            If(~frame_active, route_sel.eq(route_raw)),
        ]


        # ------------------------------------------------------------------
        # 1. Dongu kontrol mantigi (Loop Control)
        # ------------------------------------------------------------------
        self.comb += [
            self.loop0_closed.eq(~self.link0),
            self.loop1_closed.eq(~self.link1)
        ]

        # ESC ile portlar arasindaki yerel stream endpoint'leri.
        #esc_to_p1_direct   = stream.Endpoint(layout)
        #esc_to_p0_loopback = stream.Endpoint(layout)

        # ------------------------------------------------------------------
        # 2. RX AsyncFIFO: PHY RX clock domain -> sys.
        # ------------------------------------------------------------------
        #self.submodules.fifo_p0_rx = ClockDomainsRenamer({
        #    "write": "ethphy0_eth_rx",
        #    "read":  "sys",
        #})(
        #    stream.AsyncFIFO(layout=layout, depth=4, buffered=False)
        #)

        if CDC_STREAM:
            self.submodules.fifo_p0_rx = stream.ClockDomainCrossing(layout,
                        cd_from  = "ethphy0_eth_rx",
                        cd_to    = "sys",
                        depth    = self.fifo_depth,
                        buffered = True,
                        with_common_rst = True,
                    )
        else:
            self.submodules.fifo_p0_rx = PacketCDC(layout,
                        cd_from  = "ethphy0_eth_rx",
                        cd_to    = "sys",
                        depth    = self.fifo_depth,
                    )

        #fifo_p0_rx_raw = ClockDomainsRenamer({
        #    "write": "ethphy0_eth_rx",
        #    "read":  "sys"
        #})(stream.AsyncFIFO(layout, depth=512, buffered=True))

        #self.submodules.fifo_p0_rx = fifo_p0_rx_raw

        # Iki domain icin ortak senkron reset (platformada rst gecirmeyi gerektirir)
        #self.specials += [
        #    AsyncResetSynchronizer(phy0.crg.cd_eth_rx, ResetSignal("sys")),
        #]

        #self.submodules.fifo_p1_rx = ClockDomainsRenamer({
        #    "write": "ethphy1_eth_rx",
        #    "read":  "sys",
        #})(
        #    stream.AsyncFIFO(layout=layout, depth=4, buffered=False)
        #)

        if CDC_STREAM:
            self.submodules.fifo_p1_rx = stream.ClockDomainCrossing(layout,
                        cd_from  = "ethphy1_eth_rx",
                        cd_to    = "sys",
                        depth    = self.fifo_depth,
                        buffered = True,
                        with_common_rst = True,
                    )
        else:
            self.submodules.fifo_p1_rx = PacketCDC(layout,
                        cd_from  = "ethphy1_eth_rx",
                        cd_to    = "sys",
                        depth    = self.fifo_depth,
                    )

        # ------------------------------------------------------------------
        # 4. TX AsyncFIFO: sys -> PHY TX clock domain.
        # ------------------------------------------------------------------
        if CDC_STREAM:
            self.submodules.fifo_p0_tx = stream.ClockDomainCrossing(layout,
                        cd_from  = "sys",
                        cd_to    = "ethphy0_eth_tx",
                        depth    = self.fifo_depth,
                        buffered = True,
                        with_common_rst = True,
                    )
        else:
            self.submodules.fifo_p0_tx = PacketCDC(layout,
                        cd_from  = "sys",
                        cd_to    = "ethphy0_eth_tx",
                        depth    = self.fifo_depth,
                        store_forward = not self.tx_no_sf,
                    )

        if CDC_STREAM:
            self.submodules.fifo_p1_tx = stream.ClockDomainCrossing(layout,
                        cd_from  = "sys",
                        cd_to    = "ethphy1_eth_tx",
                        depth    = self.fifo_depth,
                        buffered = True,
                        with_common_rst = True,
                    )
        else:
            self.submodules.fifo_p1_tx = PacketCDC(layout,
                        cd_from  = "sys",
                        cd_to    = "ethphy1_eth_tx",
                        depth    = self.fifo_depth,
                        store_forward = not self.tx_no_sf,
                    )


        #self.submodules.fifo_p1_tx = ClockDomainsRenamer({
        #    "write": "sys",
        #    "read":  "ethphy1_eth_tx",
        #})(
        #    stream.AsyncFIFO(layout=layout, depth=4, buffered=False)
        #)


        #fifo_p1_rx_raw = ClockDomainsRenamer({
        #    "write": "ethphy1_eth_rx",
        #    "read":  "sys"
        #})(stream.AsyncFIFO(layout, depth=512, buffered=True))

        #self.submodules.fifo_p1_rx = fifo_p1_rx_raw

        # Iki domain icin ortak senkron reset (platformada rst gecirmeyi gerektirir)
        #self.specials += [
        #    AsyncResetSynchronizer(phy1.crg.cd_eth_rx, ResetSignal("sys")),
        #]

        # ------------------------------------------------------------------
        # DIRECT LOOPBACK modu (teshis): CDC FIFO'lari da atla.
        # eth_rx == eth_tx ayni clock oldugu icin phy.source -> phy.sink
        # dogrudan baglanabilir. CDC FIFO'yu izole eder.
        # ------------------------------------------------------------------
        if direct_loopback:
            self.comb += [
                phy0.source.connect(phy0.sink),
                phy1.source.connect(phy1.sink),
                esc_slave.sink.ready.eq(0),
                esc_slave.source.ready.eq(0),
            ]
            return

        self.comb += [
            phy0.source.connect(self.fifo_p0_rx.sink),
            phy1.source.connect(self.fifo_p1_rx.sink),
            self.fifo_p0_tx.source.connect(phy0.sink),
            self.fifo_p1_tx.source.connect(phy1.sink)
        ]

        # ------------------------------------------------------------------
        # RAW LOOPBACK modu (teshis): ESC'yi atla, her PHY kendi uzerinde
        # loopback yapsin. Boylece RGMII RX/TX veri yolu ve kablonun hangi
        # PHY'de oldugu dogrudan test edilir.
        # ------------------------------------------------------------------
        if raw_loopback:
            self.comb += [
                self.fifo_p0_rx.source.connect(self.fifo_p0_tx.sink),
                self.fifo_p1_rx.source.connect(self.fifo_p1_tx.sink),
                # ESC'yi bosta tut (yanlis handshake olmasin)
                esc_slave.sink.ready.eq(0),
                esc_slave.source.ready.eq(0),
            ]
            return

        # ------------------------------------------------------------------
        # 3. Stream routers in sys clock domain.
        # ------------------------------------------------------------------
        # PHY1 RX:
        #   source0: PHY1 RX -> PHY0 TX, return from downstream chain.
        #   source1: PHY1 RX -> ESC, when PHY0 link is absent.
        self.submodules.p1_rx_route = stream.Demultiplexer(layout, 2)

        # ESC input:
        #   sink0: PHY0 RX.
        #   sink1: PHY1 RX, when PHY1 is the upstream/master port.
        self.submodules.esc_in_mux = stream.Multiplexer(layout, 2)

        # ESC output:
        #   source0: ESC -> PHY1 TX.
        #   source1: ESC -> PHY0 TX, local loopback if PHY1 is down.
        self.submodules.esc_out_demux = stream.Demultiplexer(layout, 2)

        # PHY0 TX:
        #   sink0: return PHY1 RX -> PHY0 TX.
        #   sink1: ESC -> PHY0 TX local loopback.
        self.submodules.phy0_tx_mux = stream.Multiplexer(layout, 2)

        #Kural: tek cagri, producer -> consumer yonunde
        #self.comb += producer.source.connect(consumer.sink)

        # ESC baglantisi (veya bypass: mux cikisi -> demux girisi dogrudan).
        if self.esc_bypass:
            self.comb += self.esc_in_mux.source.connect(self.esc_out_demux.sink)
        elif self.fcs_none:
            # 2026-12-12: FcsReplacer'i TAMAMEN atla (referans proje gibi).
            # esc_slave.source -> esc_out_demux.sink dogrudan. IgH master testi icin.
            # 2026-12-14: ESC cikisina 1-stage REGISTER (stream.Buffer) eklendi.
            # Hipotez: ESC'nin kombinasyonel tx_data mux'i glitch uretiyor ->
            # downstream bozuluyor. Buffer ile sinir koy.
            self.submodules.esc_out_buf = esc_out_buf = stream.Buffer(layout)
            self.comb += [
                self.esc_in_mux.source.connect(esc_slave.sink),
                esc_slave.source.connect(esc_out_buf.sink),
                esc_out_buf.source.connect(self.esc_out_demux.sink),
            ]
        else:
            # 2026-12-10 FCS DUZELTME (kok neden): ESC frame'i degistirince
            # (WKC/data) orijinal FCS gecersiz olur -> master NIC CRC hatasi
            # verip frame'i DUSER (rx_errors artar, Rx=0). Cozum: ESC cikisinda
            # FCS'i yeniden hesapla. FcsReplacer store-and-forward yapar:
            # frame'i buffer'lar, ilk N-4 byte'i cikarir + CRC hesaplar, son 4
            # byte yerine yeni CRC yazar. (LiteEth Checker+Inserter ESC timing'i
            # ile `last` kaybediyordu; bu modul net calisiyor, sim PASS.)
            self.submodules.fcs = fcs = FcsReplacer(layout)
            # 2026-12-13 TEST: stream.Buffer GERI EKLENDI. Onceki buffer testi YANLIS
            # FCS (38dddd3a) ile yapilmisti -> gecersiz. Sim HARDCODE mantigini DOGRU
            # buldu ama donanim FAIL -> kombinasyonel crc_byte glitch olabilir. Buffer
            # source.data'yi register'lar -> glitch'i keser. DOGRU hardcode (bc6ea788)
            # ile test.
            self.submodules.fcs_buf = fcs_buf = stream.Buffer(layout)
            self.comb += [
                self.esc_in_mux.source.connect(esc_slave.sink),
                esc_slave.source.connect(fcs.sink),
                fcs.source.connect(fcs_buf.sink),
                fcs_buf.source.connect(self.esc_out_demux.sink),
            ]

        self.comb += [
            # --------------------------------------------------------------
            # PHY1 RX routing.
            # --------------------------------------------------------------
            #producer: fifo_p1_rx
            #consumer: demux p1_rx_route
            self.fifo_p1_rx.source.connect(self.p1_rx_route.sink),

            # 1: PHY1 RX -> PHY0 TX.
            # 0: PHY1 RX -> ESC (PHY0 disconnected, PHY1 is upstream).
            self.p1_rx_route.sel.eq(self.link0),
            #producer: demux p1_rx_route
            #consumer: mux phy0_tx_mux
            self.p1_rx_route.source1.connect(self.phy0_tx_mux.sink1),
            #producer: demux p1_rx_route
            #consumer: mux esc_in_mux
            self.p1_rx_route.source0.connect(self.esc_in_mux.sink0),

            # --------------------------------------------------------------
            # ESC input selection.
            # --------------------------------------------------------------
            #producer: fifo_p0_rx
            #consumer: mux esc_in_mux
            self.fifo_p0_rx.source.connect(self.esc_in_mux.sink1),
            # 0: PHY1 RX cikisindaki demux'tan al, 1: PHY0'dan al
            # 2026-12-09 DUZELTME: eskiden sel=link0 idi. link0=0 (inband_status
            # guvenilmez / her iki link 0) iken ESC girisi PHY1 RX'e (kablosuz
            # porta) yonleniyordu -> ESC veri almiyordu -> Rx=0.
            # Varsayilan PHY0: link0 up VEYA link1 down ise PHY0 sec.
            self.esc_in_mux.sel.eq(self.link0 | ~self.link1),

            # --------------------------------------------------------------
            # ESC output selection.
            # --------------------------------------------------------------

            # 0: ESC -> PHY1 TX, if link1 is up.
            # 1: ESC -> PHY0 TX, if link1 is down.
            self.esc_out_demux.sel.eq(self.link1),
            #producer: esc_out_demux
            #consumer: mux phy0_tx_mux
            self.esc_out_demux.source0.connect(self.phy0_tx_mux.sink0),
            # PHY1: only ESC output.
            self.esc_out_demux.source1.connect(self.fifo_p1_tx.sink),
            # --------------------------------------------------------------
            # PHY0 TX selection.
            # --------------------------------------------------------------


            # 1: return path from PHY1 RX.
            # 0: local ESC loopback.
            self.phy0_tx_mux.sel.eq(self.link1),

            # PHY0: return path or ESC local loopback.
            #producer: phy0_tx_mux
            #consumer: fifo_p0_tx
            self.phy0_tx_mux.source.connect(self.fifo_p0_tx.sink),
        ]


        # ------------------------------------------------------------------
        # 5. Frame izleme ve istatistik (sys clock domain'inde)
        # ------------------------------------------------------------------
        self.sync += [
            If(
                self.fifo_p0_rx.source.valid &
                self.fifo_p0_rx.source.ready &
                self.fifo_p0_rx.source.last,
                self.frames_p0_rx.eq(self.frames_p0_rx + 1)
            ),

            If(
                self.fifo_p1_rx.source.valid &
                self.fifo_p1_rx.source.ready &
                self.fifo_p1_rx.source.last,
                self.frames_p1_rx.eq(self.frames_p1_rx + 1)
            ),

            If(
                self.fifo_p0_tx.sink.valid &
                self.fifo_p0_tx.sink.ready &
                self.fifo_p0_tx.sink.last,
                self.frames_p0_tx.eq(self.frames_p0_tx + 1)
            ),

            If(
                self.fifo_p1_tx.sink.valid &
                self.fifo_p1_tx.sink.ready &
                self.fifo_p1_tx.sink.last,
                self.frames_p1_tx.eq(self.frames_p1_tx + 1)
            )
        ]

