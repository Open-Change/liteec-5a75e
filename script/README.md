# script/ — Kurulum, derleme, flash

## Kurulum

| Script | Görev |
|---|---|
| `install.sh` | **TEK KOMUT kurulum** (hepsini sırayla çalıştırır) |
| `install_deps.sh` | Sistem paketleri |
| `install_litex_toolchain.sh` | LiteX + OSS CAD Suite |
| `install_ethercat_master.sh` | IgH EtherCAT master |
| `install_udev.sh` | USB/JTAG udev kuralları |
| `check_env.sh` | Ortam kontrolü |

```bash
./script/install.sh              # tam kurulum
./script/install.sh --check      # sadece kontrol
./script/install.sh --driver     # sadece liteec bileşeni
```

## Derleme

| Script | Görev |
|---|---|
| `build_pin_json.sh` | **Firmware derle** (doğrula → senkronize → derle → timing) |
| `build_liteec_ecrt.sh` | `liteec` HAL bileşenini derle (`liteec.so`) |
| `gen_pin_tables.py` | Pin tablolarını üret |
| `pin_inventory_sync.py` | Pin envanterini senkronize et |

```bash
./script/build_pin_json.sh config/pin.json --check   # sadece doğrula (~2 s)
./script/build_pin_json.sh config/pin.json --build   # derle (~26 dk)
```

## Flash + çalıştırma

| Script | Görev |
|---|---|
| `flash_bitstream.sh` | Bitstream'i karta yükle (SRAM, **500 kHz**) |
| `restart_linuxcnc.sh` | EtherCAT master + LinuxCNC başlat (OP + makine ON) |

```bash
./script/flash_bitstream.sh --bit build/<bitstream>.bit
./script/restart_linuxcnc.sh
```

## Yapılandırma araçları

| Script | Görev |
|---|---|
| `pin_json_check.py` | `pin.json` doğrula (çakışma, kural, index) |
| `pin_json_format.py` | `pin.json` biçimlendir (`--check` = kontrol) |

```bash
python3 script/pin_json_check.py config/pin.json
python3 script/pin_json_format.py --check
```

## Test araçları (`test_araclari/`)

| Script | Görev |
|---|---|
| `uart_A_test.py` | UART echo testi (9600 8N1) |
| `wd_sens_test.py` | Watchdog duyarlılık testi ⚠️ (sistemi PREOP'a düşürür) |
| `stability10.sh` | 10 dk kararlılık testi |
| `stability30.sh` | 30 dk kararlılık testi |

```bash
python3 script/test_araclari/uart_A_test.py
./script/test_araclari/stability10.sh
```

## GitHub

| Script | Görev |
|---|---|
| `push_github.sh` | Depoyu GitHub'a gönder (ilk push + sonraki push'lar) |
| `check_links.py` | Markdown iç bağlantılarını doğrula (CI'da da çalışır) |

```bash
./script/push_github.sh                 # HTTPS push
./script/push_github.sh --ssh           # SSH remote
./script/push_github.sh --token ghp_xx  # HTTPS + Personal Access Token
```

> İlk push'tan önce GitHub'da **boş depo** oluşturulmalı:
> https://github.com/new → Owner `Open-Change`, Name `liteec-5a75e`
> ("Add a README" **işaretlenmez**).

## sudo / parola

Hiçbir script'te sudo parolası **gömülü değildir**. `sudo -n` kullanılır
(parola sormaz). Bir kez NOPASSWD kuralı ekleyin:

```bash
echo "$USER ALL=(ALL) NOPASSWD: /usr/sbin/ethercatctl, /usr/bin/ethercat" \
  | sudo tee /etc/sudoers.d/ethercat
sudo chmod 0440 /etc/sudoers.d/ethercat
```

Gerekirse ortam değişkeni ile parola verilebilir:

```bash
SUDO_PW=xxx ./script/restart_linuxcnc.sh
```

## Tipik akış

```bash
./script/install.sh                              # 1) kur
./script/build_pin_json.sh config/pin.json --check   # 2) doğrula
./script/build_pin_json.sh config/pin.json --build   # 3) derle
./script/flash_bitstream.sh --bit build/<x>.bit      # 4) flash
./script/restart_linuxcnc.sh                         # 5) başlat
halcmd -s getp liteec.op-state                       # 6) doğrula (27)
```
