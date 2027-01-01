# Yapılandırma — `pin.json`

`config/pin.json` dosyası **fiziksel pin yerlerini** tanımlar. PDO yapısı,
HAL pinleri ve ESI sabittir; `pin.json` yalnızca hangi pinin hangi işlevi
gördüğünü belirler.

## Yapı

```json
{
  "_meta": { ... },
  "pwm":     [ ... ],
  "stepgen": [ ... ],
  "encoder": [ ... ],
  "uart":    { ... },
  "gpio":    [ ... ]
}
```

## `_meta` — açıklama bloğu

```json
"_meta": {
  "dosya": "config/pin.json",
  "amac": "FPGA pin atamalari (PWM / stepgen / encoder / UART).",
  "kart": "Colorlight 5A-75E",
  "revision": "6.0",
  "fpga": "LFE5U-25F-6BG256C",
  "tarih": "2026-12-31",
  "pin_yazim": "KONNEKTOR PINI (j1:0, j8:6) - TERCİH EDİLEN.",
  "kural_tx_rx": "TX/cikis pinleri J1..J8 (OUTPUT), RX/giris pinleri J9..J16 (INPUT).",
  "oncelik": "ortam degiskeni (PWM_PINS=...) > pin.json > kod icindeki varsayilan",
  "dogrulama": "python3 script/pin_json_check.py config/pin.json"
}
```

## Bölümler

| Bölüm | Tip | Kanal | Doküman |
|---|---|---|---|
| `pwm` | dizi | 5 | [moduller/pwm.md](moduller/pwm.md) |
| `stepgen` | dizi | 4 | [moduller/stepgen.md](moduller/stepgen.md) |
| `encoder` | dizi | 4 | [moduller/encoder.md](moduller/encoder.md) |
| `uart` | nesne | 1 | [moduller/uart.md](moduller/uart.md) |
| `gpio` | dizi | 62 | [moduller/gpio.md](moduller/gpio.md) |

## Pin yazımı

| Biçim | Örnek | Not |
|---|---|---|
| Konnektör pini | `j1:0`, `j8:6` | **Tercih edilen** |
| FPGA ball adı | `C4`, `M9` | Kabul edilir; `pin_inventory` ile çevrilir |

## Kurallar

| Kural | Açıklama |
|---|---|
| **TX/çıkış** | `J1..J8` (OUTPUT buffer) |
| **RX/giriş** | `J9..J16` (INPUT buffer) |
| **Çakışma** | Aynı pin iki modülde kullanılamaz |
| **Shared bus** | `j1:7..j1:14` HUB75 shared bus — kullanılamaz |
| **Index** | `gpio` 0..47 · `pwm` 0..4 · `stepgen`/`encoder` 0..3 |

## Doğrulama

```bash
# Tek dosya
python3 script/pin_json_check.py config/pin.json

# Biçim kontrolü (tek satır uart kuralı)
python3 script/pin_json_format.py --check

# Pin tablolarını senkronize et
python3 script/pin_inventory_sync.py --dry-run
python3 script/gen_pin_tables.py --check
```

Beklenen: `PASS=102 FAIL=0 UYARI=2`.

## Biçim kuralı

`uart` bölümü **tek satır** yazılır (virgülden sonra boşluk yok):

```json
  "uart": {
    "serial_term": {
      "tx": "j8:0","rx": "j16:0","baud": 9600,"note": "..." },
    "uartbone": {
      "tx": "j8:0","rx": "j16:0","baud": 921600,"note": "..."}
  },
```

`pin_json_format.py` bu biçimi korur (`SOZLUK_TEK_SATIR = ("uart",)`).

## Pin değiştirme akışı

```bash
# 1) pin.json'u düzenle
# 2) Doğrula (derleme yok, ~2 s)
./script/build_pin_json.sh config/pin.json --check

# 3) Derle (~26 dk)
./script/build_pin_json.sh config/pin.json --build

# 4) Flash + başlat
openFPGALoader -c dirtyJtag --freq 500000 build/<bitstream>.bit
./script/restart_linuxcnc.sh
```

## Öncelik sırası

```
ortam değişkeni (PWM_PINS=...)  >  pin.json  >  koddaki varsayılan
```

## Derleme ortam değişkenleri

| Değişken | Değer | Açıklama |
|---|---|---|
| `PIN_JSON` | `config/pin.json` | Kullanılacak yapılandırma |
| `PHY_1000M` | `1` | 1000 Mbit PHY |
| `FIFO_DEPTH` | `1024` | **ZORUNLU** (takılmayı önler) |
| `DEBUG_PINS_ENABLE` | `0` | Debug pinleri kapalı |
| `NEXTPNR_SEED` | `3` | Yerleştirme seed |
| `SERIAL_TERM_ENABLE` | `1` | UART echo modu |
| `UARTBONE_ENABLE` | `0` | Etherbone modu (aynı pinler!) |
