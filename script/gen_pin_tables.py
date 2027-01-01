#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_pin_tables.py - docs/PIN_ADRES_TABLOSU.md bolum 4-7 URETICISI.

2026-12-25: Ilk hali /tmp/gen_pin_tables.py + /tmp/gen_pin_tables2.py idi
(kullanici: "begendim bunu kod iyi olmus. sakla ve gelistir"). Bu dosya
projede KALICI hale getirilmis, tek dosyada birlestirilmis ve gelistirilmis
surumdur.

NE YAPAR
  config/encoder_modules.json -> pin_inventory (134 pin, [X]/[ ]) verisinden
  docs/PIN_ADRES_TABLOSU.md dosyasinin MARKER'lar arasindaki bolumunu
  (4-7) YENIDEN uretir:
    4) KONNEKTOR BAZLI TABLOLAR (J1..J16)
    5) BOSTA OLAN PINLER
    6) PDO ALANI <-> PIN ILISKISI
    7) KAYNAKLAR
  Bolum 1-3 ELLE yazilmistir; bu script onlara DOKUNMAZ.

KULLANIM
  python3 scripts/gen_pin_tables.py --write      # uret + dosyaya yaz (varsayilan)
  python3 scripts/gen_pin_tables.py --check      # dosya guncel mi? (exit 0/1)
  python3 scripts/gen_pin_tables.py --validate   # sadece tutarlilik kontrolu
  python3 scripts/gen_pin_tables.py --stdout     # uretilen bolumu ekrana bas

TUTARLILIK KONTROLLERI (--validate / --check icinde de calisir)
  V1  Her konnektorde (J1..J16) 6 veri pini (HUB75 1,2,3,5,6,7) var mi
  V2  Ayni FPGA ball iki farkli pin'de kullanilmis mi (cakisma)
  V3  PWM pinleri J1..J5'te, encoder pinleri J9..J12'de mi
  V4  HUB75 shared bus (N4 N5 N3 P3 P4 M3 N1 M4) kullanilmiyor mu
  V5  pwm-04 YEDEK: pwm-04-duty/enable VAR, pwm-04-dir HAL pini YOK
  V6  summary (total/used/unused) pin_inventory ile tutarli mi
  V7  encoder pinleri (A/B/Z) 3 pin ve ayni konnektorde mi

Lisans: GPL-3.0 (proje lisansi ile ayni)
"""
import argparse
import json
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INV = os.path.join(PROJ, "config", "encoder_modules.json")
DOC = os.path.join(PROJ, "docs", "PIN_ADRES_TABLOSU.md")

MARK_BEGIN = ("<!-- GEN:BASLANGIC (scripts/gen_pin_tables.py tarafindan "
              "uretilir - ELLE DUZENLEME) -->")
MARK_END = "<!-- GEN:BITIS -->"

# Kullanici donanim degisikligi (2026-12-24): buffer IC gruplari.
# Kaynak: q3k/chubby75 hardware_V6.0.md + kullanici beyani.
BUFFER = {
    "j1": "OUTPUT (U23/U24/U28)", "j2": "OUTPUT (U23/U24/U28)",
    "j3": "OUTPUT (U23/U24/U28)", "j4": "OUTPUT (U23/U24/U28)",
    "j5": "OUTPUT (U25/U26/U27)", "j6": "OUTPUT (U25/U26/U27)",
    "j7": "OUTPUT (U25/U26/U27)", "j8": "OUTPUT (U25/U26/U27)",
    "j9": "INPUT (U14/U16/U18)", "j10": "INPUT (U14/U16/U18)",
    "j11": "INPUT (U14/U16/U18)", "j12": "INPUT (U14/U16/U18)",
    "j13": "INPUT (U9/U12/U15)", "j14": "INPUT (U9/U12/U15)",
    "j15": "INPUT (U9/U12/U15)", "j16": "INPUT (U9/U12/U15)",
}

# HUB75 ORTAK (shared) bus pinleri - v6.0 tablosu (tum konnektorlerde ayni).
SHARED_BUS = ("N4", "N5", "N3", "P3", "P4", "M3", "N1", "M4")

# Konnektor basina veri pinleri (HUB75 pin numaralari).
DATA_PINS = (1, 2, 3, 5, 6, 7)

# PWM kanallari: (kanal, pwm konn:pin, dir konn:pin, pwm ball, dir ball)
PWM_CHANNELS = [
    ("pwm-00", "j1:0", "j1:1", "C4", "D4"),
    ("pwm-01", "j2:0", "j2:1", "F3", "F5"),
    ("pwm-02", "j3:0", "j3:1", "G5", "H5"),
    ("pwm-03", "j4:0", "j4:1", "C1", "D1"),
    ("pwm-04", "j5:0", "j5:1", "G2", "G1"),
]

# Encoder kanallari: (eksen, konnektor, A, B, Z)
ENC_CHANNELS = [
    ("enc-00", "j9", "P11", "N11", "M11"),
    ("enc-01", "j10", "R14", "T14", "D16"),
    ("enc-02", "j11", "B15", "C14", "T15"),
    ("enc-03", "j12", "P13", "N12", "N13"),
]


def load_inventory(path=INV):
    """config/encoder_modules.json -> (pin_inventory, summary)."""
    with open(path) as f:
        d = json.load(f)
    return d["pin_inventory"], d.get("pin_inventory_summary", {})


def _conn_no(pin):
    """'j9:0' -> 9 ; 'clk25' -> None."""
    if not pin.startswith("j") or ":" not in pin:
        return None
    try:
        return int(pin.split(":")[0][1:])
    except ValueError:
        return None


def validate(inv, summary):
    """Tutarlilik kontrolleri (V1..V7). Donus: (hatalar, uyarilar)."""
    err, warn = [], []
    by_pin = {e["pin"]: e for e in inv}

    # V1: her konnektorde 6 veri pini
    for n in range(1, 17):
        conn = "j%d" % n
        rows = [e for e in inv if e["pin"].startswith(conn + ":")]
        got = sorted(e["hub75_pin"] for e in rows if e["hub75_pin"] <= 7)
        if got != list(DATA_PINS):
            err.append("V1: %s veri pinleri eksik/fazla: %s" % (conn, got))

    # V2: ayni FPGA ball iki farkli pin'de
    seen = {}
    for e in inv:
        fpga = e.get("fpga")
        if not fpga:
            continue
        if fpga in seen and seen[fpga] != e["pin"]:
            err.append("V2: FPGA ball %s iki pin'de: %s ve %s" % (
                fpga, seen[fpga], e["pin"]))
        seen[fpga] = e["pin"]

    # V3: PWM J1..J5, encoder J9..J12
    for name, pwm_pin, dir_pin, pwm_ball, dir_ball in PWM_CHANNELS:
        for p, ball in ((pwm_pin, pwm_ball), (dir_pin, dir_ball)):
            e = by_pin.get(p)
            if not e:
                err.append("V3: %s pini envanterde yok (%s)" % (p, name))
                continue
            if not (1 <= _conn_no(p) <= 5):
                err.append("V3: %s PWM pini J1..J5 disinda: %s" % (name, p))
            if e["fpga"] != ball:
                err.append("V3: %s %s ball uyusmuyor: %s != %s" % (
                    name, p, e["fpga"], ball))
            if not e["used"]:
                err.append("V3: %s pini [X] degil: %s" % (name, p))
    for name, conn, a, b, z in ENC_CHANNELS:
        for ball in (a, b, z):
            hit = [e for e in inv if e["fpga"] == ball]
            if not hit:
                err.append("V3: %s encoder ball envanterde yok: %s" % (
                    name, ball))
                continue
            if not hit[0]["pin"].startswith(conn + ":"):
                err.append("V3: %s encoder %s pin %s (%s konnektoru bekleniyordu)"
                           % (name, ball, hit[0]["pin"], conn))
            if not hit[0]["used"]:
                err.append("V3: %s encoder pini [X] degil: %s" % (
                    name, hit[0]["pin"]))

    # V4: shared bus kullanilmiyor
    for ball in SHARED_BUS:
        for e in inv:
            if e["fpga"] == ball and e["used"]:
                err.append("V4: shared bus pini %s KULLANILIYOR (%s)" % (
                    ball, e["pin"]))

    # V5: pwm-04 YEDEK kanal (2026-12-26: pwm-##-dir[5] -> pwm-04-dir VAR)
    pwm04 = [e for e in inv if e["pin"] == "j5:1"]
    if pwm04 and not pwm04[0]["used"]:
        warn.append("V5: pwm-04 dir pini (j5:1/G1) envanterde [ ] gorunuyor; "
                    "HAL'de pwm-04-dir pini VAR (pwm-##-dir[5]) ama bagli "
                    "DEGIL (YEDEK kanal)")

    # V6: summary tutarliligi
    used = sum(1 for e in inv if e["used"])
    if summary:
        if summary.get("total") != len(inv):
            err.append("V6: summary.total=%s, envanter=%d" % (
                summary.get("total"), len(inv)))
        if summary.get("used") != used:
            err.append("V6: summary.used=%s, sayilan=%d" % (
                summary.get("used"), used))
        if summary.get("unused") != len(inv) - used:
            err.append("V6: summary.unused=%s, sayilan=%d" % (
                summary.get("unused"), len(inv) - used))

    # V7: encoder A/B/Z ayni konnektorde ve 3 pin
    for name, conn, a, b, z in ENC_CHANNELS:
        pins = [e["pin"] for e in inv if e["fpga"] in (a, b, z)]
        if len(pins) != 3:
            err.append("V7: %s encoder 3 pin degil: %s" % (name, pins))
        if len(set(p.split(":")[0] for p in pins)) != 1:
            err.append("V7: %s encoder pinleri farkli konnektorde: %s" % (
                name, pins))
    return err, warn


def _usage_text(e):
    """Envanterdeki used_by metnini tablo hucrelerine uygun kisaltir."""
    ub = e["used_by"]
    if ub.startswith("HUB75 shared"):
        return "shared bus (kullanilmiyor)"
    return ub


def build_sections(inv, summary):
    """Bolum 4-7 metnini uretir (satir listesi)."""
    out = []
    out.append("")
    out.append("=" * 80)
    out.append("4) KONNEKTOR BAZLI TABLOLAR (J1..J16)")
    out.append("=" * 80)
    out.append("Her konnektorun 6 veri pini (HUB75 pin 1,2,3,5,6,7) listelenir.")
    out.append("Pin 8..15 ORTAK bus'tir (tum konnektorlerde ayni FPGA pini) ->")
    out.append("bolum 2'deki tabloya bakin. [X] = kullaniliyor, [ ] = bosta.")
    out.append("")
    for n in range(1, 17):
        conn = "j%d" % n
        rows = [e for e in inv if e["pin"].startswith(conn + ":")]
        used = sum(1 for e in rows if e["used"])
        out.append("#### J%d — %s — kullanilan %d/6" % (n, BUFFER[conn], used))
        out.append("")
        out.append("  | HUB75 pin | LiteX | Sinyal | FPGA | Kullanim |")
        out.append("  |-----------|-------|--------|------|----------|")
        for e in rows:
            if e["hub75_pin"] > 7:
                continue
            out.append("  | %d | %s | %s | %s | %s %s |" % (
                e["hub75_pin"], e["pin"], e["signal"], e["fpga"],
                e["mark"], _usage_text(e)))
        out.append("")

    # ---- Bolum 5: bosta pinler ----
    out.append("=" * 80)
    out.append("5) BOSTA OLAN PINLER (kullanilabilir)")
    out.append("=" * 80)
    free_out, free_in = [], []
    for e in inv:
        if e["used"] or not e["pin"].startswith("j") or e["hub75_pin"] > 7:
            continue
        (free_out if _conn_no(e["pin"]) <= 8 else free_in).append(e)
    for title, rows in (("5a) J1..J8 (OUTPUT) bosta olan pinler", free_out),
                        ("5b) J9..J16 (INPUT) bosta olan pinler", free_in)):
        out.append("%s: %d" % (title, len(rows)))
        out.append("")
        out.append("  | Konn:pin | HUB75 pin | Sinyal | FPGA |")
        out.append("  |----------|-----------|--------|------|")
        for e in rows:
            out.append("  | %s | %d | %s | %s |" % (
                e["pin"], e["hub75_pin"], e["signal"], e["fpga"]))
        out.append("")
    out.append("5c) Diger bosta pinler:")
    out.append("  - R7 (user_btn_n / KEY+) — reset/KEY icin PLANLANDI (kod yok)")
    out.append("  - M9 (J8:6) UARTBone tx + G14 (J16:0) UARTBone rx — ayrildi "
               "(varsayilan KAPALI)")
    out.append("    (2026-12-26: RX J8:5/M8'den J16:0/G14'e tasindi; J8 = OUTPUT")
    out.append("     buffer, giris okunamaz -> RX INPUT buffer'li J16'da olmali)")
    out.append("  - HUB75 shared bus: %s (8 pin, kullanilmiyor)" % " ".join(SHARED_BUS))
    out.append("  - SPI flash: N8 T8 T7 N9 (kalici flash'a YAZILMAZ)")
    out.append("  - SDRAM pinleri (kullanilmiyor)")
    out.append("")
    out.append("  TOPLAM (pin_inventory): %d pin, kullanilan %d, bosta %d" % (
        summary.get("total", len(inv)),
        summary.get("used", sum(1 for e in inv if e["used"])),
        summary.get("unused", sum(1 for e in inv if not e["used"]))))
    out.append("")

    # ---- Bolum 6: PDO <-> pin ----
    out.append("=" * 80)
    out.append("6) PDO ALANI <-> PIN ILISKISI")
    out.append("=" * 80)
    out.append("  - Fiziksel pin surulen PDO alanlari: pwm_duty[5] (RX 8..17),")
    out.append("    pwm_enable (RX 18), dir bit4..8 (RX 20..21) -> J1..J5 pwm/dir.")
    out.append("  - pwm-##-dir[5] = pwm-00-dir..pwm-04-dir (2026-12-26 DUZELTME):")
    out.append("    pwm-0N-dir = kanal N yonu (eskiden [4] idi ve 1 kayma vardi).")
    out.append("  - pwm-04 = YEDEK KANAL (kullanici 2026-12-25): pwm-04-duty /")
    out.append("    pwm-04-enable / pwm-04-dir pinleri VAR, HAL'de bagli DEGIL.")
    out.append("  - PWM1 = Z EKSENI (FoXCNC pwm1_input karsiligi, 2026-12-26):")
    out.append("    pid.z.output -> liteec.pwm-01-duty ; joint.2.amp-enable-out ->")
    out.append("    liteec.pwm-01-enable ; liteec.pwm-01-dir (OUT).")
    out.append("    scale 30003.0 / offset 50 / min-dc 1000 / max-dc 9800")
    out.append("    (litexcnc: scale 0.3333 / offset 0.005 / min-dc 0.1 / max-dc 0.98).")
    out.append("    Fiziksel: pwm = J2:1 = F3 , dir = J2:2 = F5.")
    out.append("  - pwm-##-pwm[5] (2026-12-26): PDO'ya giden duty orani (0.0..1.0),")
    out.append("    izleme pini (spindle-0-pwm ile simetrik).")
    out.append("  - pwm-##-invert-output[5] + spindle-0-invert-output (2026-12-26):")
    out.append("    litexcnc invert-output karsiligi -> FIZIKSEL CIKIS (pwm + dir)")
    out.append("    XOR'lanir (FPGA PwmGenerator.invert[i]). PDO: RxPDO offset 42")
    out.append("    (pwm_invert, bit0..4; entry 0x2021) -> RxPDO 42 -> 43 byte.")
    out.append("    false = normal (aktif HIGH) ; true = ters (aktif LOW).")
    out.append("  - gpio_out[48] (RX 2..7) / gpio_in[48] (TX 2..7): 2026-12-31'DEN")
    out.append("    ITIBAREN FIZIKSEL PIN SURER (pin.json \"gpio\" bolumu).")
    out.append("    pin.json'daki her gpio kaydi: index (0..47) + pin (jN:M) + dir")
    out.append("    (out/in). out -> pdi.gpio_out_safe[idx] -> pad (wd_ok=0 -> 0,")
    out.append("    watchdog failsafe). in -> pad -> pdi.gpio_in[idx] +")
    out.append("    gpio_in_real_mask[idx]=1 -> TxPDO gpio_in'de GERCEK GIRIS.")
    out.append("    in OLARAK TANIMLANMAYAN indeksler ESKI DAVRANISTA kalir:")
    out.append("    gpio_in = gpio_out_reg[i] ECHO'su (GERCEK loopback; 2026-12-31")
    out.append("    DUZELTME: onceden rx_byte idi -> pratikte hep 0 donuyordu).")
    out.append("    pin.json'da 63 gpio kaydi: 28 out + 35 in (bkz. bolum 4).")
    out.append("  - step_cmd[4] (RX 24..39) / step_pos_fb[4] (TX 24..39): FPGA ic")
    out.append("    stepgen (puls/dir) -> sanal encoder; step/dir CIKIS pinleri")
    out.append("    J6/J7'ye bagli (STEP_PINS / STEP_DIR_PINS, pin.json stepgen).")
    out.append("  - HAL NET -> PDO -> FIZIKSEL PIN (spindle yon + eksen enable):")
    out.append("      spindle-cw  -> gpio-out-04 -> gpio_out[48] bit4 -> j1:2 (E4)")
    out.append("      spindle-ccw -> gpio-out-05 -> gpio_out[48] bit5 -> j1:4 (D3)")
    out.append("      coolant     -> gpio-out-06 -> gpio_out[48] bit6 -> j1:5 (E3)")
    out.append("      x/y/z/a-enable -> gpio-out-00..03 -> gpio_out bit0..3 ->")
    out.append("        output1..output4 (j1:6, j2:2, j2:4, j2:5)")
    out.append("    => M3/M4 yonu FIZIKSEL olarak J1:2 = D4 (liteec.spindle-0-dir).")
    out.append("       gpio-out-04/05 FoXCNC uyumu icin korunur; pin.json ile artik")
    out.append("       FIZIKSEL karsiligi da vardir (j1:2 / j1:4).")
    out.append("  - enc_count[4] (TX 8..23): J9..J12 A/B/Z girisleri (real_sel=1 iken")
    out.append("    gercek encoder; real_sel=0 iken sanal stepgen sayimi).")
    out.append("  - spindle-0-speed-fb GERCEK GERI BESLEME DEGILDIR (duty/scale")
    out.append("    turetimi); spindle'da gercek geri besleme (encoder/FG) YOK.")
    out.append("  - status_word (TX 0..1) / wd_counter (TX 40..41): pin degil.")
    out.append("")

    # ---- Bolum 7: kaynaklar ----
    out.append("=" * 80)
    out.append("7) KAYNAKLAR")
    out.append("=" * 80)
    out.append("  - https://github.com/q3k/chubby75/blob/master/5a-75e/hardware_V6.0.md")
    out.append("  - litex-boards: litex_boards/platforms/colorlight_5a_75e.py")
    out.append("      _io_v6_0 (clk25, user_led_n, user_btn_n, eth0/eth1, eth_clocks)")
    out.append("      _connectors_v6_0 (j1..j16 pin listeleri)")
    out.append("  - config/encoder_modules.json -> pin_inventory (134 pin, [X]/[ ])")
    out.append("  - liteethercat/ethercat_soc.py: ENC_PINS, PWM_PINS, PWM_DIR_PINS,")
    out.append("      UART_TX_PIN/UART_RX_PIN, DEBUG_PINS_ENABLE")
    out.append("  - tools/pdo_map.yaml (PDO offset'leri)")
    out.append("  - src/liteec.comp (HAL pin adlari)")
    out.append("")
    out.append("  NOT: Bolum 4-7 scripts/gen_pin_tables.py ile URETILIR")
    out.append("       (--write / --check / --validate). Bolum 1-3 elle yazilmistir.")
    out.append("")
    return out


def render(inv, summary):
    """Marker'lar ARASINA yazilacak tam metin (bas/son satirlar dahil)."""
    body = build_sections(inv, summary)
    return "\n".join([MARK_BEGIN] + body + [MARK_END]) + "\n"


def split_doc(text):
    """Dosyayi (once, uretilen, sonra) olarak ayirir. Marker yoksa None.

    Uretilen bloga MARK_END'den sonraki ILK satir sonu da dahil edilir;
    boylece write_doc idempotent olur (her yazimda bos satir eklenmez).
    """
    i = text.find(MARK_BEGIN)
    j = text.find(MARK_END)
    if i < 0 or j < 0 or j < i:
        return None
    end = j + len(MARK_END)
    if text[end:end + 1] == "\n":
        end += 1
    return text[:i], text[i:end], text[end:]


def write_doc(doc=DOC, inv_path=INV):
    """Uretilen bolumu dosyaya yazar (atomik: .tmp + os.replace)."""
    inv, summary = load_inventory(inv_path)
    new = render(inv, summary)
    with open(doc) as f:
        text = f.read()
    parts = split_doc(text)
    if parts is None:
        # Marker yok -> dosyanin sonuna ekle (ilk kullanim)
        out = text.rstrip("\n") + "\n\n" + new
    else:
        out = parts[0] + new + parts[2]
    tmp = doc + ".tmp"
    with open(tmp, "w") as f:
        f.write(out)
    os.replace(tmp, doc)
    return out


def check_doc(doc=DOC, inv_path=INV):
    """Dosyadaki uretilen bolum guncel mi? (True/False)."""
    inv, summary = load_inventory(inv_path)
    new = render(inv, summary)
    with open(doc) as f:
        text = f.read()
    parts = split_doc(text)
    if parts is None:
        return False
    return parts[1] == new


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="docs/PIN_ADRES_TABLOSU.md bolum 4-7 ureticisi")
    ap.add_argument("--write", action="store_true",
                    help="uret ve dosyaya yaz (varsayilan)")
    ap.add_argument("--check", action="store_true",
                    help="dosya guncel mi? (exit 0 = guncel, 1 = eski)")
    ap.add_argument("--validate", action="store_true",
                    help="sadece tutarlilik kontrolu (V1..V7)")
    ap.add_argument("--stdout", action="store_true",
                    help="uretilen bolumu ekrana bas")
    ap.add_argument("--doc", default=DOC, help="hedef dokuman")
    ap.add_argument("--inv", default=INV, help="pin envanteri JSON")
    a = ap.parse_args(argv)

    inv, summary = load_inventory(a.inv)
    err, warn = validate(inv, summary)

    if a.stdout:
        sys.stdout.write(render(inv, summary))
        return 0

    if a.validate:
        for w in warn:
            print("UYARI: %s" % w)
        for e in err:
            print("HATA : %s" % e)
        print("VALIDATE: %d hata, %d uyari (%d pin)" % (
            len(err), len(warn), len(inv)))
        return 1 if err else 0

    if a.check:
        ok = check_doc(a.doc, a.inv)
        for w in warn:
            print("UYARI: %s" % w)
        for e in err:
            print("HATA : %s" % e)
        print("CHECK: %s (%s)" % ("GUNCEL" if ok else "ESKI - --write calistir",
                                  a.doc))
        return 0 if (ok and not err) else 1

    # varsayilan: --write
    write_doc(a.doc, a.inv)
    for w in warn:
        print("UYARI: %s" % w)
    for e in err:
        print("HATA : %s" % e)
    print("YAZILDI: %s (%d pin, %d hata, %d uyari)" % (
        a.doc, len(inv), len(err), len(warn)))
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
