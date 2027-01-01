# liteec-5a75e — Dokümanlar

**Colorlight 5A-75E** kartı üzerinde EtherCAT slave firmware'i ve LinuxCNC
sürücüsü. Yapılandırma JSON dosyası ile yapılır.

## İçindekiler

| # | Bölüm | Dosya | İçerik |
|---|---|---|---|
| 1 | **Kurulum** | [kurulum.md](kurulum.md) | Gereksinimler, araç zinciri, master kurulumu |
| 2 | **Bağlantılar** | [baglantilar.md](baglantilar.md) | Ethernet, JTAG, pin kuralları |
| 3 | **Modüller** | [moduller/index.md](moduller/index.md) | Watchdog, GPIO, PWM, StepGen, Encoder, UART |
| 4 | **Yapılandırma** | [pin-json.md](pin-json.md) | `pin.json` alan alan açıklama |
| 5 | **Derleme** | [derleme.md](derleme.md) | Derleme, flash, doğrulama |
| 6 | **Örnekler** | [ornekler.md](ornekler.md) | Hazır yapılandırmalar, HAL bağlantıları |
| 7 | **Teşekkür** | [tesekkur.md](tesekkur.md) | Kaynak projeler (B1–B8) |
| 8 | **GitHub'a yükleme** | [github-kurulum.md](github-kurulum.md) | Depo oluşturma + SSH anahtarı + push |

## Modüller

| Modül | Dosya | Kanal |
|---|---|---|
| Watchdog | [moduller/watchdog.md](moduller/watchdog.md) | 1 |
| GPIO | [moduller/gpio.md](moduller/gpio.md) | 62 pin |
| PWM | [moduller/pwm.md](moduller/pwm.md) | 5 |
| StepGen | [moduller/stepgen.md](moduller/stepgen.md) | 4 |
| Encoder | [moduller/encoder.md](moduller/encoder.md) | 4 |
| UART | [moduller/uart.md](moduller/uart.md) | 1 |

## Dizin yapısı

```
.
├── docs/                  Bu dokümanlar (md)
│   ├── index.md           İçindekiler
│   ├── kurulum.md         Kurulum
│   ├── baglantilar.md     Bağlantılar
│   ├── pin-json.md        Yapılandırma
│   ├── derleme.md         Derleme + flash
│   ├── ornekler.md        Örnekler
│   ├── tesekkur.md        Teşekkür (B1–B8)
│   ├── github-kurulum.md  GitHub'a yükleme (adım adım)
│   └── moduller/          watchdog · gpio · pwm · stepgen · encoder · uart
├── src/                   Kaynak kod
│   ├── liteec.comp        HAL bileşeni (LinuxCNC sürücüsü)
│   ├── liteec.c           Üretilen C kodu
│   ├── liteec_sim.c       Simülasyon backend'i
│   ├── serialterm.comp    UART terminal bileşeni
│   ├── include/           liteec_pdo.h · liteec_core.h · liteec_config.h
│   └── liteethercat/      FPGA gateware (LiteX/Migen, Python)
├── script/                Kurulum + derleme + flash
│   ├── install.sh         TEK KOMUT kurulum
│   ├── build_pin_json.sh  Firmware derle
│   ├── flash_bitstream.sh Karta yükle
│   ├── restart_linuxcnc.sh Master + LinuxCNC başlat
│   ├── build_liteec_ecrt.sh  HAL bileşenini derle
│   ├── check_env.sh       Ortam kontrolü
│   └── test_araclari/     Test araçları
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

## Hızlı referans

```bash
# Doğrula
./script/build_pin_json.sh config/pin.json --check

# Derle
./script/build_pin_json.sh config/pin.json --build

# Flash (SRAM)
openFPGALoader -c dirtyJtag --freq 500000 build/<bitstream>.bit

# Başlat
./script/restart_linuxcnc.sh

# Durum
halcmd -s getp liteec.op-state        # 27 = OP
halcmd -s getp liteec.connected       # TRUE
halcmd -s getp halui.machine.is-on    # TRUE
```

## Terimler

| Terim | Anlam |
|---|---|
| **PDO** | Process Data Object — çevrimsel veri (RxPDO master→slave, TxPDO slave→master) |
| **SM** | SyncManager — PDO/mailbox tamponu |
| **WKC** | Working Counter — başarılı veri değişimi sayacı |
| **AL state** | Application Layer state: 1=INIT 2=PREOP 4=SAFEOP 8=OP |
| **OP** | Operational — çevrimsel veri akışı aktif (`op-state=27`) |
| **SII** | Slave Information Interface — EEPROM kimlik bilgisi |
| **PDI** | Process Data Interface — FPGA içi PDO arayüzü |
