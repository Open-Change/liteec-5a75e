# Changelog

Bu projedeki önemli değişiklikler bu dosyada listelenir.

## [1.0.0] — 2027-01-01

### Eklenen
- **EtherCAT slave firmware** (Colorlight 5A-75E, LFE5U-25F-6BG256C)
  - RxPDO `0x1600` (43 byte) · TxPDO `0x1a00` (42 byte) · 28 entry
  - SyncManager SM0..SM3, FMMU, SII, AL state machine
- **`liteec` HAL bileşeni** (LinuxCNC sürücüsü)
  - 4 eksen (X/Y/Z/A) stepgen + encoder
  - 5 kanal PWM (kanal 0 = spindle)
  - 62 GPIO (27 out + 35 in)
  - Watchdog (15 ms) + user LED + reset
- **`pin.json` yapılandırması** — pin yerleri JSON ile tanımlanır
- **`script/install.sh`** — tek komut kurulum
- **`script/build_pin_json.sh`** — LiteX-CNC tarzı tek komut derleme
- **`script/flash_bitstream.sh`** — SRAM flash (500 kHz)
- **`script/restart_linuxcnc.sh`** — master + LinuxCNC otomatik başlatma
- **Dokümantasyon** — `docs/` (LiteX-CNC yapısı: Overview → Connections →
  Modules → Examples → Installation)
- **`docs/tesekkur.md`** — kaynak projeler (B1–B8): liteethercat, chubby75,
  litex-boards, LiteEth, IgH EtherCAT Master, linuxcnc-ethercat, LiteX-CNC,
  litexcnc_pktuart
- **`firmware/`** — en son denenen (doğrulanmış) binary'ler:
  - `pin_seed3_20270101_3bda0886.bit` (318602 B, md5 `3bda0886…`)
  - `liteec.so` (86208 B, md5 `db8b9023…`)
  - `README.md` — MD5 + test sonuçları + kullanım

### Düzeltmeler
- `restart_linuxcnc.sh`: GUI "Restart it? Yes/No" dialogu (K15)
  - `/tmp/linuxcnc.lock` bayat kilit dosyası temizlenir
  - Yetim `linuxcncsvr`/`halui`/`milltask` süreçleri öldürülür
  - HAL kalıntısı `stop` → `unload all` → `realtime stop` ile temizlenir
- `restart_linuxcnc.sh`: çalışan/manuel LinuxCNC varken restart (K16/K17)
  - `LC_PAT='linuxcnc.*ethercat\.ini'` — tam yol + kısa yol tek regex
  - `hal_kalinti()` — `halcmd -s list comp` tek satır yazar, doğru tespit
  - `LC_PID` + `kill -0` — başka örneğin HAL'i kabul edilmez
- `restart_linuxcnc.sh`: ESTOP reset + machine ON otomatik (K14)
- `flash_bitstream.sh`: `--freq 10000000` → **`--freq 500000`** (K18)
- `pin_json_format.py`: `uart` bölümü tek satır biçimi korunur

### Bilinen sınırlar
- Bitstream **SRAM**'e yüklenir (kalıcı SPI flash'a değil) — FPGA reset veya
  güç kesintisinde yeniden yüklenmelidir
- ICMP responder yok — `ping` yanıt vermez (EtherCAT çalışır)
- Gerçek (fiziksel) encoder testi ertelendi
- MPG pendant ertelendi
- 6 kanal UART planlandı (Faz 1-3)

## Ölçümler (2027-01-01)

| Test | Sonuç |
|---|---|
| Kararlılık (10 dk) | `op-state` 600/600 = 27 · ortalama 999.94 Hz |
| Master T1 | Tx errors 0 · Lost frames 0 · Frame loss 0.0% |
| UART echo | PASS=4 FAIL=1 (TX P7/j8:0) |
| Hareket `G53 X5` | pos-cmd 5.0000 · joint-fb 5.0000 |
| Watchdog duyarlılık | 1500 ms → 3907 ms sonra `connected=FALSE` |
| Regresyon | pytest 181 passed · liteec_check PASS=44 FAIL=0 |
| Timing | `eth_clocks0_rx` 128.37 MHz · `crg_clkout` 30.95 MHz |
