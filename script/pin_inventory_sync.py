#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pin_inventory_sync.py - pin.json -> config/encoder_modules.json pin_inventory.

AMAC: docs/PIN_ADRES_TABLOSU.md, config/encoder_modules.json icindeki
pin_inventory'den URETILIR (scripts/gen_pin_tables.py). pin.json'da pin
atamasi degistiginde pin_inventory GUNCELLENMEZ -> tablo BAYAT kalir
(used=False gorunur, used_by='-').

Bu script pin.json'daki TUM pin referanslarini okur ve pin_inventory'deki
  used    : True/False
  mark    : "[X]" / "[ ]"
  used_by : aciklama metni
alanlarini gunceller. Sonra:
  python3 scripts/gen_pin_tables.py --write     # dokumani yeniden uret
  python3 scripts/gen_pin_tables.py --check     # dogrula

Kullanim:
  python3 scripts/pin_inventory_sync.py --dry-run   # rapor (yazmaz)
  python3 scripts/pin_inventory_sync.py             # YAZ
"""
import json
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIN_JSON = os.path.join(PROJ, "config", "pin.json")
INV_JSON = os.path.join(PROJ, "config", "encoder_modules.json")


def pin_kullanimlari(pin):
    """pin.json -> {konnektor_pini: [kullanim metni, ...]}"""
    k = {}

    def ekle(p, metin):
        if p and ":" in str(p):
            k.setdefault(p, []).append(metin)

    for e in pin.get("pwm") or []:
        i = e.get("index")
        ad = e.get("name", "")
        ekle(e.get("pwm"), "pwm pwm-%02d pwm (%s) - dir: %s"
             % (i, ad, e.get("dir")))
        ekle(e.get("dir"), "pwm pwm-%02d direction (%s) - pwm: %s"
             % (i, ad, e.get("pwm")))
    for e in pin.get("stepgen") or []:
        i = e.get("index")
        ax = e.get("axis", "")
        ekle(e.get("step"), "stepgen axis-%02d (%s) step - dir: %s"
             % (i, ax, e.get("dir")))
        ekle(e.get("dir"), "stepgen axis-%02d (%s) dir - step: %s"
             % (i, ax, e.get("step")))
    for e in pin.get("encoder") or []:
        i = e.get("index")
        ad = e.get("name", "")
        ekle(e.get("a"), "encoder enc-%02d (%s) A" % (i, ad))
        ekle(e.get("b"), "encoder enc-%02d (%s) B" % (i, ad))
        ekle(e.get("z"), "encoder enc-%02d (%s) Z" % (i, ad))
    uart = pin.get("uart") or {}
    st = uart.get("serial_term") or {}
    if st.get("tx"):
        ekle(st["tx"], "SERIAL_TERM tx (duz UART %s 8N1) fpga>>>>tx"
             % st.get("baud", 9600))
    if st.get("rx"):
        ekle(st["rx"], "SERIAL_TERM rx (duz UART %s 8N1) fpga<<<<rx"
             % st.get("baud", 9600))
    ub = uart.get("uartbone") or {}
    if ub.get("tx"):
        ekle(ub["tx"], "UARTBone tx (opsiyonel: UARTBONE_ENABLE=1) fpga>>>>tx")
    if ub.get("rx"):
        ekle(ub["rx"], "UARTBone rx (opsiyonel: UARTBONE_ENABLE=1) fpga<<<<rx")
    for e in pin.get("gpio") or []:
        yon = e.get("dir", "out")
        ekle(e.get("pin"), "gpio-%s[%02d] %s"
             % (yon, e.get("index"), e.get("name", "")))
    return k


def main():
    dry = "--dry-run" in sys.argv
    pin = json.load(open(PIN_JSON))
    inv_d = json.load(open(INV_JSON))
    inv = inv_d["pin_inventory"]

    kullanim = pin_kullanimlari(pin)

    degisen = 0
    for e in inv:
        p = e.get("pin", "")
        if ":" not in p:
            continue                      # eth/clk25/LED/KEY -> DOKUNMA
        h75 = e.get("hub75_pin")
        if h75 is not None and h75 > 7:
            continue                      # shared bus (E/A/B/C/D/CLK/STB/OE) -> DOKUNMA
        metinler = kullanim.get(p)
        if metinler:
            yeni_used = True
            yeni_mark = "[X]"
            # 2026-12-31: MEVCUT used_by metni KORUNUR (elle yazilmis aciklamalar
            # ve testlerin bekledigi format: "encoder enc-motor-00 pin_A" vb).
            # Yalnizca pin.json'da YENI kullanilan (used=False -> True) pinler
            # icin metin uretilir.
            if e.get("used") and e.get("used_by") and e.get("used_by") != "-":
                yeni_ub = e["used_by"]
            else:
                yeni_ub = " ; ".join(metinler)
        else:
            yeni_used = False
            yeni_mark = "[ ]"
            yeni_ub = "-"
        if (e.get("used") != yeni_used or e.get("mark") != yeni_mark
                or e.get("used_by") != yeni_ub):
            degisen += 1
            if dry:
                print("  %-7s %-4s used %s->%s | %s"
                      % (p, e.get("fpga"), e.get("used"), yeni_used,
                         yeni_ub[:60]))
            e["used"] = yeni_used
            e["mark"] = yeni_mark
            e["used_by"] = yeni_ub

    # ozet
    used = sum(1 for e in inv if e.get("used"))
    inv_d["pin_inventory_summary"] = {
        "total": len(inv), "used": used, "unused": len(inv) - used}

    print("=== PIN_INVENTORY SYNC (pin.json -> encoder_modules.json) ===")
    print("  pin.json pin referansi : %d" % sum(len(v) for v in kullanim.values()))
    print("  degisen kayit          : %d" % degisen)
    print("  ozet                   : %s" % inv_d["pin_inventory_summary"])

    if dry:
        print("")
        print("--dry-run: YAZILMADI")
        return 0

    with open(INV_JSON, "w") as f:
        json.dump(inv_d, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("")
    print("YAZILDI: %s" % INV_JSON)
    print("SONRAKI: python3 scripts/gen_pin_tables.py --write")
    return 0


if __name__ == "__main__":
    sys.exit(main())
