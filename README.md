# liteec-5a75e

**EtherCAT slave firmware + LinuxCNC driver for Colorlight 5A-75E (Lattice ECP5)**

[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)
[![LinuxCNC](https://img.shields.io/badge/LinuxCNC-2.9%2B-green.svg)](https://linuxcnc.org/)
[![FPGA](https://img.shields.io/badge/FPGA-ECP5%20LFE5U--25F-orange.svg)](https://github.com/enjoy-digital/litex)
[![EtherCAT](https://img.shields.io/badge/EtherCAT-slave-red.svg)](https://gitlab.com/etherlab.org/ethercat)

LinuxCNC için **EtherCAT slave** firmware'i ve sürücüsü. Kart üzerinde
**Lattice ECP5 (LFE5U-25F-6BG256C)** FPGA bulunur; firmware LiteX ile
üretilir, yapılandırma **JSON** dosyası ile yapılır.

> Bu proje [LiteX-CNC](https://github.com/Peter-van-Tol/LiteX-CNC)
> projesinin yapısı örnek alınarak hazırlanmıştır:
> `docs/ → src/ → script/ → config/ → examples/`

---

## Neden `liteec-5a75e`?

| Parça | Anlamı |
|---|---|
| **liteec** | LinuxCNC HAL bileşeninin adı (`loadrt liteec`) — projenin kalbi |
| **5a75e** | Hedef kart: **Colorlight 5A-75E** (Lattice ECP5 25F) |

Kısa, akılda kalıcı ve aranabilir: `liteec` + kart modeli.

**Depo:** https://github.com/Open-Change/liteec-5a75e

---

## Özet

| | |
|---|---|
| **Kart** | Colorlight 5A-75E v6.0 |
| **FPGA** | LFE5U-25F-6BG256C (ECP5 25F) |
| **Slave kimliği** | Vendor `0xdeadbabe` · Product `0x00000001` · Rev `0x00c0ffee` |
| **Haberleşme** | EtherCAT (100 Mbit/s, MII) |
| **Saatler** | `eth_clocks0_rx` 128.37 MHz · `crg_clkout` 30.95 MHz |
| **PDO** | RxPDO `0x1600` 43 byte · TxPDO `0x1a00` 42 byte (17 + 11 = 28 entry) |
| **Domain** | 128 byte · WorkingCounter 1/3 |
| **Sürücü** | `liteec` HAL bileşeni (LinuxCNC) |
| **Yapılandırma** | `config/pin.json` |

## Dizin yapısı

```
.
├── README.md              Bu dosya
├── LICENSE                GPL-3.0
├── CHANGELOG.md           Sürüm geçmişi
├── docs/                  Dokümantasyon (md)
│   ├── index.md           İçindekiler
│   ├── kurulum.md         Kurulum
│   ├── baglantilar.md     Ethernet / JTAG / pin kuralları
│   ├── pin-json.md        pin.json alan alan açıklama
│   ├── derleme.md         Derleme + flash + doğrulama
│   ├── ornekler.md        Örnekler + HAL bağlantıları
│   ├── tesekkur.md        Teşekkür — kaynak projeler (B1–B8)
│   └── moduller/          watchdog · gpio · pwm · stepgen · encoder · uart
├── src/                   Kaynak kod
│   ├── liteec.comp        HAL bileşeni (LinuxCNC sürücüsü)
│   ├── liteec.c           Üretilen C kodu
│   ├── liteec_sim.c       Simülasyon backend'i
│   ├── serialterm.comp    UART terminal bileşeni
│   ├── include/           liteec_pdo.h · liteec_core.h · liteec_config.h
│   └── liteethercat/      FPGA gateware (LiteX/Migen, Python)
├── script/                Kurulum + derleme + flash scriptleri
│   ├── install.sh         TEK KOMUT kurulum
│   ├── build_pin_json.sh  Firmware derle
│   ├── flash_bitstream.sh Karta yükle
│   ├── restart_linuxcnc.sh Master + LinuxCNC başlat
│   ├── build_liteec_ecrt.sh  HAL bileşenini derle
│   ├── check_env.sh       Ortam kontrolü
│   └── pin_json_*.py      Yapılandırma araçları
├── config/                Çalışma yapılandırması
│   ├── pin.json           Pin atamaları
│   ├── encoder_modules.json  Pin envanteri (pin_json_check için)
│   ├── ethercat.ini       LinuxCNC ini
│   ├── ethercat.hal       HAL bağlantıları
│   └── ethercat-slave.xml ESI (slave tanımı)
├── firmware/              En son denenen (doğrulanmış) binary'ler
│   ├── pin_seed3_20270101_3bda0886.bit   FPGA bitstream (SRAM)
│   ├── liteec.so          LinuxCNC HAL bileşeni
│   └── README.md          MD5 + test sonuçları + kullanım
└── examples/
    └── pin_simple.json    En sade pin.json örneği
```

## Kurulum

### 1. Tek komut

```bash
git clone https://github.com/Open-Change/liteec-5a75e.git
cd liteec-5a75e
./script/install.sh
```

`install.sh` sırayla: sistem paketleri → LiteX + OSS CAD Suite → IgH EtherCAT
master → udev kuralları → `liteec` HAL bileşeni → ortam kontrolü.

### 2. Sadece kontrol

```bash
./script/install.sh --check
```

### 3. Sadece sürücü

```bash
./script/install.sh --driver
```

## Hızlı başlangıç

### A) Hazır binary ile (derleme yok — en hızlı)

`firmware/` dizininde **en son denenen (doğrulanmış)** bitstream + HAL
bileşeni hazır:

```bash
# 1) Bitstream'i karta yükle (SRAM, 500 kHz ZORUNLU)
openFPGALoader -c dirtyJtag --freq 500000 firmware/pin_seed3_20270101_3bda0886.bit

# 2) HAL bileşenini yerine koy
cp firmware/liteec.so src/liteec.so

# 3) Master + LinuxCNC başlat (OP + makine ON otomatik)
./script/restart_linuxcnc.sh

# 4) Doğrula
halcmd -s getp liteec.op-state      # 27 beklenir
```

Ayrıntı: [firmware/README.md](firmware/README.md)

### B) Kaynaktan derleyerek

```bash
# 1) Yapılandırmayı doğrula (derleme yok, ~2 s)
./script/build_pin_json.sh config/pin.json --check

# 2) Firmware derle (~26 dk)
./script/build_pin_json.sh config/pin.json --build

# 3) Bitstream'i karta yükle (SRAM, 500 kHz ZORUNLU)
./script/flash_bitstream.sh --bit build/<bitstream>.bit

# 4) Master + LinuxCNC başlat (OP + makine ON otomatik)
./script/restart_linuxcnc.sh

# 5) Doğrula
halcmd -s getp liteec.op-state      # 27 beklenir
halcmd -s getp liteec.connected     # TRUE
halcmd -s getp halui.machine.is-on  # TRUE
```

## Modüller

| Modül | Kanal | Açıklama | Doküman |
|---|---|---|---|
| Watchdog | 1 | 15 ms zaman aşımı, FPGA tarafı sayaç | [docs/moduller/watchdog.md](docs/moduller/watchdog.md) |
| GPIO | 62 pin (27 out + 35 in) | PDO'da 48 out + 48 in bit | [docs/moduller/gpio.md](docs/moduller/gpio.md) |
| PWM | 5 | Kanal 0 = spindle, 1 = Z ekseni | [docs/moduller/pwm.md](docs/moduller/pwm.md) |
| StepGen | 4 | X / Y / Z / A | [docs/moduller/stepgen.md](docs/moduller/stepgen.md) |
| Encoder | 4 | A/B/Z, sanal veya gerçek | [docs/moduller/encoder.md](docs/moduller/encoder.md) |
| UART | 1 | `serial_term` (9600) / `uartbone` (921600) | [docs/moduller/uart.md](docs/moduller/uart.md) |

## Dokümanlar

| Bölüm | Dosya |
|---|---|
| İçindekiler | [docs/index.md](docs/index.md) |
| Kurulum | [docs/kurulum.md](docs/kurulum.md) |
| Bağlantılar | [docs/baglantilar.md](docs/baglantilar.md) |
| Modüller | [docs/moduller/index.md](docs/moduller/index.md) |
| Yapılandırma (`pin.json`) | [docs/pin-json.md](docs/pin-json.md) |
| Derleme + flash | [docs/derleme.md](docs/derleme.md) |
| Örnekler | [docs/ornekler.md](docs/ornekler.md) |
| Teşekkür | [docs/tesekkur.md](docs/tesekkur.md) |

## Sık karşılaşılan sorunlar

| Belirti | Neden | Çözüm |
|---|---|---|
| `ethercat slaves` boş, `Rx frames: 0` | FPGA'da bitstream yok (SRAM silinmiş) | Bitstream'i yeniden yükle |
| `fails to open device / JTAG init failed` | DirtyJTAG frekansı yüksek | `--freq 500000` kullan |
| `HAL: ERROR: duplicate component name` | Eski LinuxCNC/HAL kalıntısı | `halcmd stop` → `unload all` → `realtime stop` |
| `machine.is-on=FALSE` | E-stop zinciri | `./script/restart_linuxcnc.sh` |
| GUI'de "Restart it? Yes/No" | `/tmp/linuxcnc.lock` bayat | `rm -f /tmp/linuxcnc.lock` |

## Teşekkür

Tam liste: **[docs/tesekkur.md](docs/tesekkur.md)**

| # | Proje | Adres | Katkı |
|---|---|---|---|
| B1 | **liteethercat** | https://github.com/romanetz/liteethercat | **Ana temel** (GPL-3.0) |
| B2 | chubby75 (q3k) | https://github.com/q3k/chubby75 | Colorlight 5A-75E v6.0 pinleri |
| B2 | chubby75 (cleverfox) | https://github.com/cleverfox/chubby75 | `hardware_V8.2.md` — kart V8.2 |
| B3 | litex-boards | https://github.com/litex-hub/litex-boards | Kart tanımı |
| B4 | LiteEth | https://github.com/enjoy-digital/liteeth | Ethernet PHY/MAC |
| B5 | IgH EtherCAT Master | https://gitlab.com/etherlab.org/ethercat | Master sürücüsü |
| B6 | linuxcnc-ethercat | https://github.com/linuxcnc-ethercat/linuxcnc-ethercat | `lcec` HAL bileşeni |
| B7 | **LiteX-CNC** | https://github.com/Peter-van-Tol/LiteX-CNC | Modüller, HAL pin adları, proje yapısı |
| B8 | litexcnc_pktuart | https://github.com/antoxa-kylibin/litexcnc_pktuart | Paket tabanlı UART |

## GitHub'a gönderme

Depo hazır (`git init` + 2 commit). GitHub'a göndermek için:

```bash
# 1) GitHub'da bos depo olustur (bir kez):
#    https://github.com/new  ->  Owner: Open-Change  Name: liteec-5a75e
#    "Add a README" ISARETLEMEYIN

# 2) Kimlik dogrulama (birini secin):
#    a) SSH:   ssh-keygen -t ed25519 -C "eposta" -f ~/.ssh/id_ed25519
#              cat ~/.ssh/id_ed25519.pub  ->  https://github.com/settings/keys
#    b) Token: https://github.com/settings/tokens  (classic, 'repo' yetkisi)

# 3) Gonder
./script/push_github.sh                 # HTTPS
./script/push_github.sh --ssh           # SSH
./script/push_github.sh --token ghp_xx  # HTTPS + token
```

Hedef: https://github.com/Open-Change/liteec-5a75e

## Katkı

Katkılar memnuniyetle karşılanır! Ayrıntı: [CONTRIBUTING.md](CONTRIBUTING.md)

```bash
# Hızlı kontrol (PR öncesi)
python3 script/check_links.py
python3 -m py_compile script/*.py
bash -n script/*.sh
python3 script/pin_json_check.py config/pin.json
```

| Tür | Yol |
|---|---|
| Hata bildirimi | [Issue](../../issues/new?template=bug_report.md) |
| Özellik isteği | [Issue](../../issues/new?template=feature_request.md) |
| Kod / doküman | Fork → branch → PR |

## Lisans

GPL-3.0 — bkz. [LICENSE](LICENSE)
