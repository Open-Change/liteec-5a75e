#!/usr/bin/env python3
"""check_links.py - Markdown ic baglantilarini dogrula.

Kullanim:
    python3 script/check_links.py            # tum .md dosyalari
    python3 script/check_links.py docs/      # sadece bir dizin

Cikis kodu: 0 = tum baglantilar gecerli, 1 = kirik baglanti var.
"""
import os
import re
import sys

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)#]+)")

# GitHub'a ozgu (dosya sisteminde karsiligi olmayan) yollar -> atlanir
GITHUB_ONLY = ("issues/", "pulls/", "discussions/", "releases/", "wiki/")


def main():
    kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hedef = sys.argv[1] if len(sys.argv) > 1 else "."
    hedef = os.path.join(kok, hedef)

    toplam = 0
    hatali = []

    for dizin, _alt, dosyalar in os.walk(hedef):
        if ".git" in dizin.split(os.sep):
            continue
        for ad in sorted(dosyalar):
            if not ad.endswith(".md"):
                continue
            yol = os.path.join(dizin, ad)
            try:
                icerik = open(yol, encoding="utf-8").read()
            except OSError as e:
                print("  OKUNAMADI: %s (%s)" % (yol, e))
                continue
            for m in LINK_RE.finditer(icerik):
                hedef_yol = m.group(1).strip()
                if hedef_yol.startswith(("http://", "https://", "mailto:")):
                    continue
                # GitHub'a ozgu yollar (issues/new?template=..., pulls/...)
                if any(g in hedef_yol for g in GITHUB_ONLY):
                    continue
                toplam += 1
                tam = os.path.normpath(os.path.join(dizin, hedef_yol))
                if not os.path.exists(tam):
                    hatali.append((os.path.relpath(yol, kok), hedef_yol))

    print("kontrol edilen ic baglanti: %d" % toplam)
    if hatali:
        print("KIRIK BAGLANTI: %d" % len(hatali))
        for dosya, link in hatali:
            print("  %s -> %s" % (dosya, link))
        return 1
    print("SONUC: PASS (kirik baglanti yok)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
