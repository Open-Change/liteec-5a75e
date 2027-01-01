#!/usr/bin/env bash
# restart_linuxcnc.sh - EtherCAT master + LinuxCNC guvenilir restart (3 denemeli)
#
# 2026-12-24: Bu arac daha once /tmp/restart_linuxcnc.sh olarak yazilmisti;
# PC degisimi/restart ile /tmp temizlenince kayboldu -> scripts/ altina
# KALICI olarak alindi. /tmp/restart_linuxcnc.sh'e sembolik kopya cikarilir.
#
# Ne yapar:
#   1) Eski linuxcnc / rtapi_app kalintilarini temizler
#      (kalinti -> "duplicate component name" hatasi)
#   2) EtherCAT master'i durdurup baslatir, 12 s bekler
#      (master taramasi sirasinda "Waited 3 seconds for master" hatasini onler)
#   3) LinuxCNC'yi config/ethercat.ini ile baslatir, HAL hazir olana kadar bekler
#   4) ESTOP RESET + MACHINE ON (otomatik) — GUI'de "Reset"/"Power on"
#      tuslarina basmak GEREKMEZ (2026-12-31 eklendi)
#   5) Basarisizsa 3 denemeye kadar tekrarlar
#
# Kullanim: ./scripts/restart_linuxcnc.sh
set -u
PROJ=/home/tevfik/Masaüstü/ethercatSlave
LC_LOG=/tmp/linuxcnc_run.log

# ---------------------------------------------------------------------------
# SUDO — parola bu dosyada GOMULU DEGIL (public repoda parola tutulmaz).
# Uc yol (sirayla denenir):
#   1) SUDO_PW ortam degiskeni:   SUDO_PW=xxx ./script/restart_linuxcnc.sh
#   2) NOPASSWD sudoers kurali (ONERILEN — parola hic gerekmez):
#        echo "$USER ALL=(ALL) NOPASSWD: /usr/sbin/ethercatctl, /usr/bin/ethercat" \
#          | sudo tee /etc/sudoers.d/ethercat
#        sudo chmod 0440 /etc/sudoers.d/ethercat
#   3) terminalde interaktif: sudo parolayi sorar
# ---------------------------------------------------------------------------
SUDO_PW="${SUDO_PW:-}"
sudo_run() {
  if [ -n "$SUDO_PW" ]; then
    echo "$SUDO_PW" | sudo -S "$@" 2>/dev/null
  else
    sudo -n "$@" 2>/dev/null || sudo "$@" 2>/dev/null
  fi
}

echo "== 1) eski surecler temizleniyor =="
# NOT (K15, 2027-01-01): /usr/bin/linuxcnc baslaticisi /tmp/linuxcnc.lock
# dosyasini KONTROL EDER; dosya varsa "LinuxCNC is still running. Restart
# it?" sorusunu sorar. DISPLAY tanimli ise bu soru Tk MESSAGEBOX olarak
# ekrana gelir ve script orada BLOKE olur (kullanici Yes/No secene kadar).
# SIGKILL ile oldurulen linuxcnc, trap 'Cleanup' calistiramadigi icin
# kilit dosyasini SILMEZ -> bir sonraki restart'ta dialog cikar.
# Cozum: (a) once TERM (Cleanup kilidi siler), (b) sonra KILL,
#        (c) kalan kilit dosyasini ve acik dialog penceresini ZORLA temizle.
# K17 (2027-01-01): DESEN HATASI — `pkill -f 'linuxcnc ethercat.ini'` MANUEL GUI
# baslatmasini YAKALAMAZ. GUI'de cmdline tam yoldur:
#   /bin/bash /usr/bin/linuxcnc /home/.../config/ethercat.ini
# -> arada "linuxcnc ethercat.ini" dizisi YOKTUR. Sonuc: eski ornek yasamaya
# devam eder, HAL'i ayakta kalir; script "HAL hazir" sanip estop reset dener
# ama halui pinleri yoktur -> makine ON olamaz (kanit: 2027-01-01 15:50 z6).
# Cozum: kisa yol + tam yol icin TEK regex.
LC_PAT='linuxcnc.*ethercat\.ini'
if pgrep -f "$LC_PAT" >/dev/null 2>&1; then
  echo "  calisan LinuxCNC bulundu -> kapatiliyor (TERM)"
fi
pkill -TERM -f "$LC_PAT" 2>/dev/null
# K16 (2027-01-01): SABIT 3 s YETMIYOR. TERM alan baslatici trap 'Cleanup'
# calistirir: KillTaskWithTimeout (linuxcncsvr/halui/milltask) + halcmd stop +
# halcmd unload all + realtime stop + NML shm temizligi. Bu 3 s'den uzun
# surebilir. Eski Cleanup YENI baslatmanin HAL'ini unload ederse:
#   HAL ayakta (liteec.connected=TRUE, op-state=27) AMA halui YOK
#   -> "halui.machine.is-on: pin not found" -> makine ON olamaz.
# (kanit: 2027-01-01 15:24 z3 testi — linuxcnc CALISIRKEN restart denemesi)
# Cozum: surecler GERCEKTEN bitene kadar bekle (max 20 s, 0.5 s adim).
for k in $(seq 1 40); do
  if ! pgrep -f "$LC_PAT" >/dev/null 2>&1 && \
     ! pgrep -f 'linuxcncsvr' >/dev/null 2>&1 && \
     ! pgrep -f 'halui' >/dev/null 2>&1 && \
     ! pgrep -f 'milltask' >/dev/null 2>&1 && \
     ! pgrep -f 'rtapi_app' >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done
pkill -KILL -f "$LC_PAT" 2>/dev/null
pkill -KILL -f '/usr/bin/linuxcnc' 2>/dev/null
pkill -KILL -f rtapi_app 2>/dev/null
# K15b: baslatici SIGKILL ile olunce trap 'Cleanup' calismaz -> linuxcncsvr,
# halui, milltask YETIM kalir ("duplicate component name" / pin cakismasi).
# Bu uc surec adi yukaridaki desenlere UYMAZ -> acikca oldurulur.
pkill -KILL -f 'linuxcncsvr' 2>/dev/null
pkill -KILL -f 'halui' 2>/dev/null
pkill -KILL -f 'milltask' 2>/dev/null
# Acik "Restart it?" Tk dialogu (wish8.6) -> kapat
pkill -KILL -f 'wish8.6' 2>/dev/null
sleep 1
# Bayat kilit dosyasi -> sil (yoksa asagida dialog cikar)
if [ -f /tmp/linuxcnc.lock ]; then
  echo "  bayat /tmp/linuxcnc.lock silindi (dialog onlendi)"
  rm -f /tmp/linuxcnc.lock
fi
# K15c: SIGKILL edilen linuxcnc, trap 'Cleanup' calistiramaz -> HAL bilesenleri
# ve rtapi_app KERNEL modullerinde YUKLU kalir. Yeni baslatma o zaman
# "HAL: ERROR: duplicate component name 'iocontrol'/'halui'/'liteec'/'tpmod'"
# + "function 'liteec.read' may only be added to one thread" hatalariyla
# coker. Cozum: HAL'i duzgun kapat (stop -> unload all -> realtime stop).
# K17b (2027-01-01): `halcmd -s list comp` TEK SATIR yazar ve satir
# "halcmd<PID>" ile BASLAR -> eski kontrol `grep -qv '^halcmd'` TUM satiri
# eliyordu, kalinti HIC tespit edilmiyordu (K15c hic calismadi).
# Dogru kontrol: satiri bosluklardan bol, halcmd* disinda bilesen ara.
hal_kalinti() {
  halcmd -s list comp 2>/dev/null | tr ' ' '\n' | \
    grep -qE '^(liteec|iocontrol|halui|motmod|tpmod|homemod|trivkins|axisui|inihal)$'
}
if hal_kalinti; then
  echo "  HAL kalintisi bulundu -> stop + unload all + realtime stop"
  halcmd -s stop >/dev/null 2>&1
  halcmd -s unload all >/dev/null 2>&1
  sleep 1
  halcmd -s unload all >/dev/null 2>&1
  realtime stop >/dev/null 2>&1
  sleep 1
  if hal_kalinti; then
    echo "  UYARI: HAL kalintisi SURUYOR -> ikinci temizlik"
    halcmd -s unload all >/dev/null 2>&1
    realtime stop >/dev/null 2>&1
    sleep 1
  fi
fi

echo "== 2) EtherCAT master restart + 12 s bekleme =="
sudo_run /usr/sbin/ethercatctl stop >/dev/null 2>&1
sleep 2
sudo_run /usr/sbin/ethercatctl start >/dev/null 2>&1
sleep 12
ethercat slaves 2>&1 | head -3

echo "== 3) LinuxCNC baslatiliyor (config/ethercat.ini) =="
for try in 1 2 3; do
  cd "$PROJ/config" || exit 1
  # K15: kilit dosyasi kalirsa /usr/bin/linuxcnc Tk dialogu acar -> BLOKE.
  # Her denemeden ONCE zorla temizle.
  rm -f /tmp/linuxcnc.lock
  pkill -KILL -f 'wish8.6' 2>/dev/null
  DISPLAY=:0.0 nohup linuxcnc ethercat.ini > "$LC_LOG" 2>&1 &
  LC_PID=$!
  for i in $(seq 1 20); do
    sleep 2
    # NOT (K11 dersi, 2026-12-29): `halcmd -s show pin <olmayan>` EXIT=0
    # dondurur (bos cikti) -> hazir kontrolu icin KULLANILAMAZ.
    # `halcmd -s getp <pin>` pin yoksa EXIT=1 dondurur -> DOGRU kontrol.
    # K17c (2027-01-01): "HAL hazir" YALNIZCA bizim baslattigimiz surec
    # yasiyorsa kabul edilir. Aksi halde BASKA bir LinuxCNC orneginin HAL'i
    # (ornek: manuel GUI baslatmasi) "hazir" sanilir -> estop reset bosuna
    # gider, halui pinleri kaybolur (kanit: 2027-01-01 15:50 z6 testi).
    if ! kill -0 "$LC_PID" 2>/dev/null; then
      echo "deneme $try: baslattigimiz linuxcnc oldu (PID $LC_PID) -> tekrar"
      break
    fi
    if halcmd -s getp liteec.connected >/dev/null 2>&1 && \
       halcmd -s getp halui.machine.is-on >/dev/null 2>&1; then
      echo "deneme $try: HAL hazir (t=$((i*2))s)"
      # Pinler HAL'e parca parca eklenir -> hepsi gorunene kadar bekle
      # (max 10 s, 1 s adim), sonra ozeti yazdir.
      # K16: halui pinleri de beklenir. liteec.connected VAR ama halui YOK
      # durumu (eski Cleanup yeni HAL'i bozdu) "HAL hazir" SAYILMAZ.
      for k in $(seq 1 10); do
        hepsi=1
        for p in liteec.connected liteec.error liteec.op-state \
                 liteec.wkc liteec.slave-al-state \
                 halui.machine.is-on halui.estop.is-activated; do
          halcmd -s getp "$p" >/dev/null 2>&1 || { hepsi=0; break; }
        done
        [ "$hepsi" = "1" ] && break
        sleep 1
      done
      # NOT: halcmd getp tek pin alir -> dongu ile okunur
      for p in liteec.connected liteec.error liteec.op-state \
               liteec.wkc liteec.slave-al-state; do
        printf '  %-24s = ' "$p"
        halcmd -s getp "$p" 2>&1 | tail -1
      done

      # ------------------------------------------------------------------
      # 4) ESTOP RESET + MACHINE ON (OTOMATIK)
      # ------------------------------------------------------------------
      # 2026-12-31: Kullanici geri bildirimi — script LinuxCNC'yi baslatiyor
      # ama makine ESTOP'ta kaliyordu; GUI'de "Reset" (F1) + "Power on" (F2)
      # tuslarina elle basmak gerekiyordu. Artik script kendisi yapar.
      #
      # Zincir (config/ethercat.hal bolum 9):
      #   iocontrol.0.user-enable-out AND ecat-ok -> iocontrol.0.emc-enable-in
      #   halui.estop.reset  -> iocontrol.0.user-reset (estop temizle)
      #   halui.machine.on   -> iocontrol.0.user-enable-out (enable ver)
      # Dogrulama: halui.machine.is-on=TRUE, halui.estop.is-activated=FALSE
      echo "== 4) ESTOP RESET + MACHINE ON (otomatik) =="
      # ONCE OP BEKLE (max 30 s): estop zinciri ecat-ok'a bagli
      # (iocontrol.0.user-enable-out AND ecat-ok -> emc-enable-in).
      # HAL hazir oldugu anda slave hala PREOP olabilir (master taramasi
      # yeni bitmis olur) -> erken estop reset BOSUNA gider.
      for k in $(seq 1 15); do
        ec_ok="$(halcmd -s getp liteec.connected 2>/dev/null | tail -1)"
        ec_err="$(halcmd -s getp liteec.error 2>/dev/null | tail -1)"
        [ "$ec_ok" = "TRUE" ] && [ "$ec_err" = "FALSE" ] && break
        sleep 2
      done
      if [ "$ec_ok" != "TRUE" ] || [ "$ec_err" != "FALSE" ]; then
        echo "  UYARI: EtherCAT saglikli degil (connected=$ec_ok error=$ec_err)"
        echo "         estop zinciri ecat-ok'a bagli -> machine ON olmayabilir."
        echo "         Cozum: sudo ethercat states OP"
        echo "                ./scripts/restart_linuxcnc.sh"
      else
        echo "  EtherCAT OP (connected=TRUE error=FALSE)"
      fi
      ison=""; estop=""
      for k in 1 2 3; do
        halcmd -s setp halui.estop.reset 1 >/dev/null 2>&1
        sleep 0.4
        halcmd -s setp halui.estop.reset 0 >/dev/null 2>&1
        sleep 0.4
        halcmd -s setp halui.machine.on 1 >/dev/null 2>&1
        sleep 0.8
        halcmd -s setp halui.machine.on 0 >/dev/null 2>&1
        sleep 0.5
        ison="$(halcmd -s getp halui.machine.is-on 2>/dev/null | tail -1)"
        estop="$(halcmd -s getp halui.estop.is-activated 2>/dev/null | tail -1)"
        if [ "$ison" = "TRUE" ] && [ "$estop" = "FALSE" ]; then
          echo "  machine.is-on=TRUE  estop.is-activated=FALSE  (deneme $k)"
          break
        fi
        echo "  deneme $k: is-on=$ison estop=$estop -> tekrar"
        sleep 1
      done
      if [ "$ison" != "TRUE" ] || [ "$estop" != "FALSE" ]; then
        echo "  UYARI: machine ON olmadi (is-on=$ison estop=$estop)"
        echo "         Elle: GUI'de Reset (F1) + Power on (F2)"
        echo "         veya: halcmd -s setp halui.estop.reset 1 ; sleep 0.4"
        echo "               halcmd -s setp halui.estop.reset 0"
        echo "               halcmd -s setp halui.machine.on 1"
      else
        for j in 0 1 2 3; do
          printf '  joint.%s.amp-enable-out = %s\n' "$j" \
            "$(halcmd -s getp "joint.$j.amp-enable-out" 2>/dev/null | tail -1)"
        done
      fi
      exit 0
    fi
  done
  echo "deneme $try: BASARISIZ -> temizlik + tekrar"
  pkill -KILL -f "$LC_PAT" 2>/dev/null
  pkill -KILL -f '/usr/bin/linuxcnc' 2>/dev/null
  pkill -KILL -f rtapi_app 2>/dev/null
  pkill -KILL -f 'linuxcncsvr' 2>/dev/null
  pkill -KILL -f 'halui' 2>/dev/null
  pkill -KILL -f 'milltask' 2>/dev/null
  pkill -KILL -f 'wish8.6' 2>/dev/null
  rm -f /tmp/linuxcnc.lock
  # K16/K17b: basarisiz denemede de HAL kalintisini temizle (yoksa sonraki
  # deneme "duplicate component name" ile duser).
  if hal_kalinti; then
    halcmd -s stop >/dev/null 2>&1
    halcmd -s unload all >/dev/null 2>&1
    sleep 1
    halcmd -s unload all >/dev/null 2>&1
    realtime stop >/dev/null 2>&1
  fi
  sleep 3
done

echo "HATA: LinuxCNC 3 denemede baslamadi (log: $LC_LOG)"
tail -20 "$LC_LOG" 2>&1
exit 1
