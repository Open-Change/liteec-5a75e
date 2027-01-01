#!/usr/bin/env python3
"""wd_sens_test.py - watchdog-timeout-ms duyarlilik testi.

connected pinini busy-loop ile izler, `ethercat states PREOP` gonderir ve
connected FALSE oldugu ana kadar gecen sureyi olcer. Iki farkli timeout
degeri ile calistirilir; sure farki timeout farkini yansitmalidir.

2026-12-31 DUZELTME (adim 270):
  Eski surum `halcmd -s net wdtest-conn liteec.connected wdtest.conn`
  kullaniyordu. liteec.connected ZATEN `ecat-connected` sinyaline bagli
  oldugu icin net komutu BASARISIZ oluyor, h["conn"] daima False kaliyordu
  -> "once connected = False", "connected FALSE oldu: 0 ms sonra" (YANLIS
  OLCUM). Ayrica `unlinkp liteec.connected` da pinin gercek sinyalini
  koparma riski tasiyordu.
  YENI: hal.get_value("liteec.connected") ile dogrudan HAL shared
  memory'den okunur (component olusturulduktan sonra cagrilabilir) ->
  hizli (fork/exec yok) + dogru. Pin/sinyal baglantisina DOKUNULMAZ.
"""
import subprocess
import sys
import time

import hal

TIMEOUT_MS = int(sys.argv[1]) if len(sys.argv) > 1 else 15

h = hal.component("wdtest")
h.ready()

subprocess.run(["halcmd", "-s", "setp", "liteec.watchdog-timeout-ms", str(TIMEOUT_MS)],
               capture_output=True)
time.sleep(0.3)

print("watchdog-timeout-ms = %d ms" % TIMEOUT_MS)
print("once connected = %s" % hal.get_value("liteec.connected"))

# PREOP komutunu arka planda baslat
# NOT: sudo parolasi bu dosyada GOMULU DEGIL (public repoda parola tutulmaz).
#   - NOPASSWD sudoers kurali varsa `sudo -n` parola sormadan calisir (ONERILEN)
#   - yoksa terminalde parola sorulur
p = subprocess.Popen(["sudo", "-n", "ethercat", "states", "PREOP"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True)

t0 = time.perf_counter()
t_false = None
t_wkc0 = None
while time.perf_counter() - t0 < 10.0:
    # wkc=0 -> master'in LRW frame'ine cevap gelmiyor -> watchdog sayaci
    # bu andan itibaren islemeye baslar (comp: wd_elapsed_ns += period).
    if t_wkc0 is None and hal.get_value("liteec.wkc") == 0:
        t_wkc0 = time.perf_counter()
    if not hal.get_value("liteec.connected"):
        t_false = time.perf_counter()
        break

p.wait(timeout=10)
dt = (t_false - t0) * 1000.0 if t_false else None
print("connected FALSE oldu: %s" % ("%.0f ms sonra" % dt if dt else "OLMADI (10 s)"))
if t_wkc0 is not None and t_false is not None:
    # ASIL OLCUM: wkc=0 (watchdog baslangici) -> connected FALSE arasi
    print("wkc=0 -> connected FALSE: %.0f ms  (watchdog-timeout-ms = %d)"
          % ((t_false - t_wkc0) * 1000.0, TIMEOUT_MS))
elif t_wkc0 is None:
    print("wkc=0 GORULMEDI (wkc pin degeri: %s)" % hal.get_value("liteec.wkc"))
print("son: connected=%s error=%s al-state=%s wkc=%s" % (
    hal.get_value("liteec.connected"), hal.get_value("liteec.error"),
    hal.get_value("liteec.slave-al-state"), hal.get_value("liteec.wkc")))
h.exit()
