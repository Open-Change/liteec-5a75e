#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""uart_A_test.py - PC'den 'A' gonder, FPGA'den 'A' echo bekle (osilaskop testi).

AMAC: UART hattini (FPGA TX = pin.json uart.serial_term.tx , FPGA RX = .rx)
      osiloskopla kontrol etmek icin TEKRARLI, ZAMAN DAMGALI 'A' (0x41)
      gonderimi yapmak ve FPGA echo'sunu (SERIAL_TERM: RX->TX echo) dogrulamak.

DONANIM (pin.json'dan OKUNUR — 2027-01-01: tx j8:6 -> j8:0 (P7) tasindi):
    FPGA TX  P7  (j8:0)   >>>>>>>>>>>>  adaptor RXD
    FPGA RX  G14 (j16:0)  <<<<<<<<<<<<  adaptor TXD
    GND ortak (J8 pin 4 / J16 pin 4)
    NOT: pin degisirse pin.json'u duzenle -> bu script yeni pini kendisi yazar.

BITSTREAM: SERIAL_TERM_ENABLE=1 olmali (echo FPGA'da):
    build/hedef_serialterm_seed3_20261227_0ee19430.bit   (9600 8N1)
    NOT: UARTBone bitstream'inde (921600, binary) ECHO YOKTUR ->
         bu testte echo gelmez (sadece --sadece-gonder ile TX olculur).

KULLANIM:
    python3 scripts/test_araclari/uart_A_test.py
    python3 scripts/test_araclari/uart_A_test.py --port /dev/ttyUSB0 --adet 5
    python3 scripts/test_araclari/uart_A_test.py --sadece-gonder   # echo bekleme
    python3 scripts/test_araclari/uart_A_test.py --byte 0x3F       # '?' -> 'O' testi

OSILASKOP NOTU:
    Her gonderimden once --on-bekle ms (varsayilan 300 ms) beklenir -> hat
    IDLE (HIGH) kalir, osiloskop tetik alabilir. 9600 baud'da 1 byte = 10 bit
    = 1.042 ms. 'A' = 0x41 = 0b01000001 (LSB first) ->
      start(0) 1 0 0 0 0 0 1 0 stop(1)
    FPGA TX hatti 5V lojik (74HC245 OUTPUT buffer), FPGA RX hatti bolucu ile
    ~2.1-3.2V (VIH min 2.0V).
"""
import argparse
import json
import os
import sys
import time

try:
    import serial
except ImportError:
    print("HATA: pyserial yok (python3-serial paketi gerekli)")
    raise SystemExit(1)


# ---------------------------------------------------------------------------
# 2027-01-01: UART pinleri pin.json'dan okunur (sabit M9/J8:7 YAZILMAZ).
#   pin.json: uart.serial_term.tx / .rx  (konnektor pini: j8:0, j16:0)
#   ball adi pin_inventory'den cozulur (j8:0 -> P7, j16:0 -> G14)
# ---------------------------------------------------------------------------
_PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _uart_pin_metni():
    """(tx_metin, rx_metin) -> ('P7/j8:0', 'G14/j16:0') ; hata olursa '?'."""
    tx, rx = "?", "?"
    try:
        pj = json.load(open(os.path.join(_PROJ, "config", "pin.json"),
                            encoding="utf-8"))
        st = (pj.get("uart") or {}).get("serial_term") or {}
        tx = st.get("tx") or "?"
        rx = st.get("rx") or "?"
        # konnektor pini -> ball (pin_inventory)
        inv = json.load(open(os.path.join(_PROJ, "config",
                                          "encoder_modules.json"),
                             encoding="utf-8")).get("pin_inventory") or []
        b2p = {e.get("pin"): e.get("fpga") for e in inv}
        tx = "%s/%s" % (b2p.get(tx, "?"), tx)
        rx = "%s/%s" % (b2p.get(rx, "?"), rx)
    except Exception:
        pass
    return tx, rx


TX_PIN, RX_PIN = _uart_pin_metni()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyUSB0", help="seri port")
    ap.add_argument("--baud", type=int, default=9600,
                    help="baud (SERIAL_TERM=9600 ; UARTBone=921600)")
    ap.add_argument("--adet", type=int, default=5, help="kac kez gonderilecek")
    ap.add_argument("--byte", default="0x41",
                    help="gonderilecek byte (varsayilan 0x41 = 'A')")
    ap.add_argument("--on-bekle", type=float, default=300.0,
                    help="her gonderimden once bekleme (ms) - osiloskop tetigi")
    ap.add_argument("--echo-bekle", type=float, default=500.0,
                    help="echo icin bekleme suresi (ms)")
    ap.add_argument("--sadece-gonder", action="store_true",
                    help="echo beklemeden sadece gonder (TX hatti olcumu)")
    ap.add_argument("--surekli", action="store_true",
                    help="SUREKLI 'A' akisi: --sure boyunca durmadan gonder "
                         "(osilaskop icin; echo'lar da sayilir)")
    ap.add_argument("--sure", type=float, default=30.0,
                    help="--surekli modda toplam sure (sn, varsayilan 30)")
    ap.add_argument("--bosluk-ms", type=float, default=5.0,
                    help="--surekli modda iki 'A' arasi bosluk (ms, varsayilan 5)")
    a = ap.parse_args()

    try:
        gonder = int(a.byte, 0)
    except ValueError:
        gonder = ord(a.byte[0])
    if not 0 <= gonder <= 0xFF:
        print("HATA: byte 0..255 olmali")
        return 1

    print("=== UART 'A' TESTI ===")
    print("  port      : %s @ %d 8N1" % (a.port, a.baud))
    print("  gonderilen: 0x%02X (%r)" % (gonder, chr(gonder)))
    print("  adet      : %d" % a.adet)
    print("  on-bekle  : %.0f ms (osilaskop tetigi icin IDLE sure)" % a.on_bekle)
    print("  mod       : %s" % ("SADECE GONDER (echo bekleme YOK)"
                                 if a.sadece_gonder else "gonder + echo bekle"))
    print("  bit suresi: %.3f ms (1 byte = 10 bit = %.3f ms)"
          % (1000.0 / a.baud, 10000.0 / a.baud))
    print("")

    try:
        s = serial.Serial(a.port, a.baud, bytesize=8, parity="N",
                          stopbits=1, timeout=0.05)
    except Exception as e:
        print("HATA: port acilamadi: %s" % e)
        print("  - ls -l %s" % a.port)
        print("  - kullanici 'dialout' grubunda mi? (id | tr ',' '\\n' | grep dialout)")
        print("  - port baska surec tarafindan tutuluyor mu? (pgrep -a -f litex_server)")
        return 1

    s.reset_input_buffer()
    s.reset_output_buffer()

    # ------------------------------------------------------------------
    # SUREKLI MOD: osiloskop icin durmadan 'A' gonder (echo'lar sayilir)
    # ------------------------------------------------------------------
    if a.surekli:
        print("=== SUREKLI 'A' AKISI (%.0f sn, bosluk %.1f ms) ===" % (a.sure, a.bosluk_ms))
        print("  PC  -> FPGA RX (%s) : surekli 0x%02X" % (RX_PIN, gonder))
        print("  FPGA-> PC  RX (%s)    : echo (SERIAL_TERM bitstream)" % TX_PIN)
        print("  Osiloskop: iki hatti da olcun (TX ve RX).")
        print("  Durdurmak: Ctrl+C")
        print("")
        t_bas = time.time()
        gonderilen = 0
        echo_ok = 0
        echo_farkli = 0
        echo_yok = 0
        son_rapor = t_bas
        try:
            while time.time() - t_bas < a.sure:
                s.write(bytes([gonder]))
                gonderilen += 1
                # echo'yu kisa sure bekle (bloklamadan)
                b = s.read(1)
                if b:
                    if b[0] == gonder:
                        echo_ok += 1
                    else:
                        echo_farkli += 1
                else:
                    echo_yok += 1
                if a.bosluk_ms > 0:
                    time.sleep(a.bosluk_ms / 1000.0)
                # her 5 s'de ozet
                if time.time() - son_rapor >= 5.0:
                    son_rapor = time.time()
                    gecen = son_rapor - t_bas
                    print("  t=%5.1f s  gonderilen=%d (%.0f/s)  echo_ok=%d  "
                          "echo_farkli=%d  echo_yok=%d"
                          % (gecen, gonderilen, gonderilen / gecen,
                             echo_ok, echo_farkli, echo_yok))
        except KeyboardInterrupt:
            print("  (Ctrl+C ile durduruldu)")
        s.close()
        gecen = time.time() - t_bas
        print("")
        print("SONUC: sure=%.1f s  gonderilen=%d (%.0f/s)  echo_ok=%d  "
              "echo_farkli=%d  echo_yok=%d"
              % (gecen, gonderilen, gonderilen / max(gecen, 0.001),
                 echo_ok, echo_farkli, echo_yok))
        if echo_ok == 0:
            print("  ECHO YOK -> FPGA TX hattinda sinyal beklenmiyor.")
            print("  Kontrol: (1) RX/TX ters mi (caprazla), (2) GND ortak mi,")
            print("  (3) SERIAL_TERM bitstream yuklu mu, (4) direnc bolucu,")
            print("  (5) osiloskop: FPGA RX (%s) hattinda 'A' cercevesi var mi?" % RX_PIN)
            return 1
        print("  ECHO CALISIYOR -> FPGA TX (%s) hattinda 'A' gorulmeli." % TX_PIN)
        return 0

    pass_n = 0
    fail_n = 0
    t_bas = time.time()

    for i in range(1, a.adet + 1):
        # osiloskop tetigi icin IDLE sure
        time.sleep(a.on_bekle / 1000.0)
        s.reset_input_buffer()
        t0 = time.time()
        s.write(bytes([gonder]))
        s.flush()
        print("  [%d/%d] t=%.3f s  GONDERILDI 0x%02X  (TX hatti: %s)"
              % (i, a.adet, t0 - t_bas, gonder, TX_PIN))

        if a.sadece_gonder:
            continue

        # echo bekle
        t_echo = None
        veri = b""
        son = time.time() + a.echo_bekle / 1000.0
        while time.time() < son:
            b = s.read(1)
            if b:
                veri += b
                if t_echo is None:
                    t_echo = time.time()
                if len(veri) >= 1:
                    break
        if veri:
            dt = (t_echo - t0) * 1000.0
            ok = veri[0] == gonder
            if ok:
                pass_n += 1
            else:
                fail_n += 1
            print("        ECHO 0x%02X (%r)  %.1f ms sonra  -> %s"
                  % (veri[0], chr(veri[0]), dt, "PASS" if ok else "FAIL (farkli)"))
        else:
            fail_n += 1
            print("        ECHO YOK (%.0f ms beklendi) -> FAIL" % a.echo_bekle)

    s.close()
    print("")
    if a.sadece_gonder:
        print("SONUC: %d gonderim yapildi (echo bekleme YOK)." % a.adet)
        print("  Osiloskop: FPGA RX (%s) hattinda 0x%02X cercevesi gorulmeli" % RX_PIN
              % gonder)
        print("  (start=0 + 8 bit LSB first + stop=1 ; 9600 baud'da 1.042 ms)")
        return 0
    print("SONUC: PASS=%d FAIL=%d (toplam %d)" % (pass_n, fail_n, a.adet))
    if fail_n:
        print("  ECHO GELMIYORSA: (1) RX/TX ters bagli olabilir -> caprazla,")
        print("  (2) GND ortak mi, (3) baud 9600 mu, (4) SERIAL_TERM bitstream")
        print("  yuklu mu (UARTBone bitstream'de echo YOKTUR),")
        print("  (5) direnc bolucu var mi (FPGA RX esigi).")
        print("  Ayrintili teshis: pin_mapping/UART_ARDUINO_BAGLANTI.txt bolum 5")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
