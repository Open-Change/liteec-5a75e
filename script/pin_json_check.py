#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pin_json_check.py - config/pin.json DOGRULAMA (derlemeden ONCE).

Kontroller:
  A) JSON gecerli + beklenen bolumler (pwm, stepgen, encoder, uart)
  B) Pin adi cozulur: FPGA ball (C4) veya konnektor pini (j1:0) -> ball
  C) Pin v6.0 tablosunda VAR mi (config/encoder_modules.json pin_inventory)
  D) CAKISMA yok: ayni ball iki kez kullanilmamis
  E) YON: cikis pinleri (pwm, pwm dir, step, step dir, uart tx) J1..J8
          (OUTPUT buffer) ; giris pinleri (encoder a/b/z, uart rx) J9..J16
          (INPUT buffer) olmali
  F) ETH / clk25 / LED / KEY pinleriyle cakisma yok
  G) Sayilar: PWM 5, stepgen 4, encoder 4, UART 1

Kullanim:
  python3 scripts/pin_json_check.py                 # config/pin.json
  python3 scripts/pin_json_check.py <dosya.json>
Cikis kodu: 0 = PASS, 1 = FAIL
"""
import json
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INV = os.path.join(PROJ, "config", "encoder_modules.json")

PASS = 0
FAIL = 0
UYARI = 0


def ok(msg):
    global PASS
    PASS += 1
    print("  PASS : %s" % msg)


def no(msg):
    global FAIL
    FAIL += 1
    print("  FAIL : %s" % msg)


def uyar(msg):
    global UYARI
    UYARI += 1
    print("  UYARI: %s" % msg)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        PROJ, "config", "pin.json")
    print("=== PIN.JSON DOGRULAMA ===")
    print("  dosya: %s" % path)

    # --- A) JSON ---
    if not os.path.isfile(path):
        no("dosya yok: %s" % path)
        return 1
    try:
        d = json.load(open(path))
    except Exception as e:
        no("JSON gecersiz: %s" % e)
        return 1
    ok("JSON gecerli")

    # --- envanter (v6.0 tablosu) ---
    inv = json.load(open(INV))["pin_inventory"]
    ball2pin = {}      # ball -> konnektor pini (orn C4 -> j1:0)
    pin2ball = {}      # konnektor pini -> ball
    for e in inv:
        if ":" in e.get("pin", ""):
            pin2ball[e["pin"]] = e["fpga"]
            ball2pin.setdefault(e["fpga"], e["pin"])
    # ETH / clk25 / LED / KEY (konnektor disi) pinleri
    ozel = {}
    for e in inv:
        if ":" not in e.get("pin", ""):
            ozel[e["fpga"]] = e["pin"]

    def coz(p):
        """'j1:0' -> ('C4', 'j1:0') ; 'C4' -> ('C4', 'j1:0') ; bilinmiyorsa (p, None)"""
        if not p:
            return None, None
        p = p.strip()
        if ":" in p:
            return pin2ball.get(p, p), p
        return p, ball2pin.get(p)

    # --- pin listesi topla: (kaynak, pin_str, yon) ---
    # yon: 'out' = J1..J8 (OUTPUT buffer) ; 'in' = J9..J16 (INPUT buffer)
    kullanim = []   # (etiket, pin_str, yon)

    for e in d.get("pwm") or []:
        i = e.get("index", "?")
        kullanim.append(("pwm-%s pwm" % i, e.get("pwm"), "out"))
        kullanim.append(("pwm-%s dir" % i, e.get("dir"), "out"))
    for e in d.get("stepgen") or []:
        i = e.get("index", "?")
        kullanim.append(("stepgen-%s step" % i, e.get("step"), "out"))
        kullanim.append(("stepgen-%s dir" % i, e.get("dir"), "out"))
    for e in d.get("encoder") or []:
        i = e.get("index", "?")
        kullanim.append(("enc-%s a" % i, e.get("a"), "in"))
        kullanim.append(("enc-%s b" % i, e.get("b"), "in"))
        kullanim.append(("enc-%s z" % i, e.get("z"), "in"))
    uart = d.get("uart") or {}
    for ad in ("serial_term", "uartbone"):
        u = uart.get(ad) or {}
        if u.get("tx"):
            kullanim.append(("%s tx" % ad, u.get("tx"), "out"))
        if u.get("rx"):
            kullanim.append(("%s rx" % ad, u.get("rx"), "in"))

    # 2026-12-31: GPIO (adlandirilmis IO pinleri)
    #   { "index": 4, "name": "spindle-cw", "pin": "j1:2", "dir": "out" }
    gpio = d.get("gpio") or []
    gpio_idx = {}   # (dir, index) -> name  (tekrar kontrolu)
    for e in gpio:
        idx = e.get("index")
        ad = e.get("name", "?")
        yon = e.get("dir", "out")
        if not isinstance(idx, int) or not (0 <= idx <= 47):
            no("gpio '%s': index %r gecersiz (0..47 olmali)" % (ad, idx))
            continue
        if yon not in ("out", "in"):
            no("gpio '%s': dir '%s' gecersiz ('out' veya 'in')" % (ad, yon))
            continue
        if (yon, idx) in gpio_idx:
            no("gpio '%s': (%s, %d) zaten '%s' tarafindan kullaniliyor"
               % (ad, yon, idx, gpio_idx[(yon, idx)]))
        else:
            gpio_idx[(yon, idx)] = ad
        kullanim.append(("gpio-%s[%d] %s" % (yon, idx, ad), e.get("pin"), yon))

    # --- B/C) cozumleme + varlik ---
    print("--- B/C) pin cozumleme + v6.0 tablosu ---")
    gorulen = {}     # ball -> etiket (cakisma kontrolu)
    for etiket, p, yon in kullanim:
        if not p:
            uyar("%s: pin bos (atlandi)" % etiket)
            continue
        ball, kpin = coz(p)
        if kpin is None:
            no("%s: '%s' v6.0 tablosunda YOK (ball da konnektor pini de degil)"
               % (etiket, p))
            continue
        if ball in ozel:
            no("%s: '%s' (%s) OZEL pin (%s) -> kullanilamaz"
               % (etiket, p, ball, ozel[ball]))
            continue
        ok("%s = %s (%s)" % (etiket, ball, kpin))

        # --- D) cakisma ---
        if ball in gorulen:
            onceki = gorulen[ball]
            # serial_term <-> uartbone AYNI pinleri paylasir (TASARIM: ayni anda
            # acilamaz -> ethercat_soc.py ValueError). Bu FAIL degil UYARI.
            if ("serial_term" in etiket and "uartbone" in onceki) or \
               ("uartbone" in etiket and "serial_term" in onceki):
                uyar("TASARIM: %s ile %s ayni ball (%s) -> ayni anda ACILAMAZ"
                     % (etiket, onceki, ball))
            else:
                no("CAKISMA: %s ile %s ayni ball (%s)" % (etiket, onceki, ball))
        else:
            gorulen[ball] = etiket

        # --- E) yon ---
        conn_no = int(kpin.split(":")[0][1:])
        if yon == "out" and conn_no > 8:
            no("%s: '%s' (%s) J%d -> CIKIS pini J1..J8 (OUTPUT buffer) olmali"
               % (etiket, p, ball, conn_no))
        elif yon == "in" and conn_no <= 8:
            no("%s: '%s' (%s) J%d -> GIRIS pini J9..J16 (INPUT buffer) olmali"
               % (etiket, p, ball, conn_no))

    # --- G) sayilar ---
    print("--- G) sayilar ---")
    for ad, beklenen in (("pwm", 5), ("stepgen", 4), ("encoder", 4)):
        n = len(d.get(ad) or [])
        if n == beklenen:
            ok("%s: %d (beklenen %d)" % (ad, n, beklenen))
        else:
            uyar("%s: %d (beklenen %d) - PDO/HAL sabit 5/4/4" % (ad, n, beklenen))
    if uart.get("serial_term"):
        ok("uart.serial_term tanimli")
    else:
        uyar("uart.serial_term tanimli degil")
    n_out = sum(1 for e in gpio if e.get("dir", "out") == "out")
    n_in = sum(1 for e in gpio if e.get("dir") == "in")
    if gpio:
        ok("gpio: %d out + %d in (toplam %d / 48+48)" % (n_out, n_in, len(gpio)))
    else:
        uyar("gpio bolumu YOK (gpio_out/gpio_in fiziksel pin surulmez)")

    print("")
    print("=== SONUC: PASS=%d FAIL=%d UYARI=%d ===" % (PASS, FAIL, UYARI))
    if FAIL:
        print("SONUC: FAIL -> pin.json duzeltilmeden DERLEME YAPMA")
        return 1
    print("SONUC: PASS -> derleme icin: PIN_JSON=%s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
