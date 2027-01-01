#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pin_json_format.py - pin.json'u KOMPAKT duzene cevirir.

Amac: "gpio" (ve pwm/stepgen/encoder) kayitlarini TEK SATIRDA yazmak
(json.dump indent=2 her alani ayri satira boluyor -> dosya 572 satir oluyor).

Hedef bicim:
  "gpio": [
    { "index": 4, "name": "spindle-cw", "pin": "j1:2", "dir": "out", "note": "E4 - spindle CW (M3)" },
    { "index": 5, "name": "spindle-ccw", "pin": "j1:4", "dir": "out", "note": "D3 - spindle CCW (M4)" },
    ...
  ]

Kullanim:
  python3 scripts/pin_json_format.py            # pin.json'u yeniden yaz
  python3 scripts/pin_json_format.py --check    # sadece kontrol (yazmaz)
"""
import json
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIN_JSON = os.path.join(PROJ, "config", "pin.json")

# tek satirda yazilacak liste bolumleri
KOMPAKT = ("pwm", "stepgen", "encoder", "gpio")

# 2027-01-01: SOZLUK bolumleri (uart) -> her alt-kayit TEK SATIR.
# Kullanici bicimi (elle yazildi, korunacak):
#   "uart": {
#     "serial_term": {
#       "tx": "j8:6","rx": "j16:0","baud": 9600,"note": "..." },
#     "uartbone": {
#       "tx": "j8:6","rx": "j16:0","baud": 921600,"note": "..."}
#   },
# NOT: alanlar arasinda virgulden SONRA BOSLUK YOK (", " degil ",").
SOZLUK_TEK_SATIR = ("uart",)


def _satir(e):
    """Bir kaydi tek satir JSON'a cevir (alan sirasi korunur)."""
    return json.dumps(e, ensure_ascii=False)


def _sozluk_satiri(e):
    """Sozluk kaydini tek satir JSON'a cevir: 'k': v,'k2': v2

    Virgulden sonra BOSLUK YOK (kullanici bicimi). Degerler json.dumps ile
    kacislanir -> note icindeki ', ' bozulmaz.
    """
    return ",".join(
        "%s: %s" % (json.dumps(k, ensure_ascii=False),
                    json.dumps(v, ensure_ascii=False))
        for k, v in e.items())


def _pin_sirasi(e):
    """gpio kaydini J sirasina gore siralama anahtari.

    'j1:2' -> (1, 2) ; 'j13:0' -> (13, 0)
    Once dir (out < in), sonra konnektor no, sonra pin no.
    """
    pin = str(e.get("pin", ""))
    if ":" in pin:
        c, p = pin.split(":", 1)
        try:
            return (0 if e.get("dir", "out") == "out" else 1,
                    int(c[1:]), int(p))
        except ValueError:
            pass
    return (2, 999, 999)


def sirala(d):
    """gpio listesini J sirasina gore siralar (index'ler DEGISMEZ)."""
    g = d.get("gpio")
    if not g:
        return 0
    yeni = sorted(g, key=_pin_sirasi)
    d["gpio"] = yeni
    return len(yeni)


def main():
    check = "--check" in sys.argv
    d = json.load(open(PIN_JSON))

    # 2026-12-31: gpio listesini J sirasina gore siralar (j1:2, j1:4, ... j16:6)
    n_sirali = sirala(d)

    out = []
    out.append("{")

    # _meta (normal, indent=2)
    if "_meta" in d:
        meta = json.dumps(d["_meta"], indent=2, ensure_ascii=False)
        meta = "\n".join("  " + l for l in meta.split("\n"))
        out.append('  "_meta": ' + meta.lstrip() + ",")

    anahtarlar = [k for k in d if k != "_meta"]
    for ki, k in enumerate(anahtarlar):
        v = d[k]
        son = "," if ki < len(anahtarlar) - 1 else ""
        if k in KOMPAKT and isinstance(v, list):
            out.append('  "%s": [' % k)
            for i, e in enumerate(v):
                virgul = "," if i < len(v) - 1 else ""
                out.append("    %s%s" % (_satir(e), virgul))
            out.append("  ]" + son)
        elif k in SOZLUK_TEK_SATIR and isinstance(v, dict):
            # 2027-01-01: uart -> her alt-kayit TEK SATIR (kullanici bicimi)
            #   "uart": {
            #     "serial_term": {
            #       "tx": "j8:6","rx": "j16:0","baud": 9600,"note": "..." },
            #     "uartbone": {
            #       "tx": "j8:6","rx": "j16:0","baud": 921600,"note": "..."}
            #   },
            out.append('  "%s": {' % k)
            alt = list(v.items())
            for i, (ak, av) in enumerate(alt):
                virgul = "," if i < len(alt) - 1 else ""
                if isinstance(av, dict):
                    out.append('    "%s": {' % ak)
                    # son kayit: "}" (bosluksuz) ; digerleri: " },"
                    kapanis = " }" + virgul if virgul else "}"
                    out.append("      %s%s" % (_sozluk_satiri(av), kapanis))
                else:
                    out.append("    %s: %s%s" % (
                        json.dumps(ak, ensure_ascii=False),
                        json.dumps(av, ensure_ascii=False), virgul))
            out.append("  }" + son)
        else:
            # diger sozlukler: indent=2
            s = json.dumps(v, indent=2, ensure_ascii=False)
            s = "\n".join("  " + l for l in s.split("\n"))
            out.append('  "%s": %s%s' % (k, s.lstrip(), son))

    out.append("}")
    yeni = "\n".join(out) + "\n"

    # JSON gecerliligi
    json.loads(yeni)

    eski_satir = len(open(PIN_JSON).read().split("\n"))
    yeni_satir = len(yeni.split("\n"))
    print("=== PIN.JSON FORMAT ===")
    print("  dosya      : %s" % PIN_JSON)
    print("  eski satir : %d" % eski_satir)
    print("  yeni satir : %d" % yeni_satir)
    print("  gpio kayit : %d (tek satir, J sirasinda)" % n_sirali)

    if check:
        mevcut = open(PIN_JSON).read()
        if mevcut == yeni:
            print("  SONUC: ZATEN KOMPAKT")
            return 0
        print("  SONUC: FORMAT FARKLI (--check: yazilmadi)")
        return 1

    with open(PIN_JSON, "w") as f:
        f.write(yeni)
    print("  YAZILDI")
    return 0


if __name__ == "__main__":
    sys.exit(main())
