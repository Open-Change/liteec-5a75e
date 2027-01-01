# GPIO

Dijital giriş/çıkış. PDO'da **48 çıkış + 48 giriş bit** olarak taşınır;
`pin.json` içinde tanımlı pin sayısı kadar kanal kullanılabilir.

## Yapılandırma

```json
"gpio": [
  { "index": 4, "name": "spindle-cw",  "pin": "j1:2", "dir": "out", "note": "spindle CW (M3)" },
  { "index": 5, "name": "spindle-ccw", "pin": "j1:4", "dir": "out", "note": "spindle CCW (M4)" },
  { "index": 6, "name": "coolant",     "pin": "j1:5", "dir": "out", "note": "sogutma (M8/M9)" }
]
```

| Alan | Tip | Açıklama |
|---|---|---|
| `index` | 0..47 | PDO bit numarası (HAL pin numarası ile aynı) |
| `name` | string | İsteğe bağlı ad (dokümantasyon amaçlı) |
| `pin` | string | Konnektör pini (`j1:2`) veya FPGA ball adı |
| `dir` | `out` / `in` | Yön — `out` için `J1..J8`, `in` için `J9..J16` |
| `note` | string | İsteğe bağlı açıklama |

## Mevcut dağılım

| | Sayı |
|---|---|
| Toplam kayıt | **62** |
| Çıkış (`out`) | 27 |
| Giriş (`in`) | 35 |
| PDO kapasitesi | 48 out + 48 in bit |

> **NOT:** `index` 23 boştur (eski `output21` kaydı silindi — `j8:0` pini
> UART TX'e verildi). Boş index'in HAL pini serbesttir, bağlı değildir.

## PDO alanları

| Alan | Bayt | Bit | Yön |
|---|---|---|---|
| `gpio_out` | 2..7 | 48 | RxPDO (master → slave) |
| `gpio_in` | TxPDO | 48 | TxPDO (slave → master) |

## HAL pinleri

| Pin | Tip | Yön | Açıklama |
|---|---|---|---|
| `liteec.gpio-out-NN` | bit | IN | Dijital çıkış (RxPDO `gpio_out` bit NN) |
| `liteec.gpio-in-NN` | bit | OUT | Dijital giriş (TxPDO `gpio_in` bit NN) |
| `liteec.gpio-invert-out-NN` | bit | RW | Çıkışı tersle (comp içinde XOR) |

`NN` = 00..47 (iki hane).

## Örnek HAL bağlantısı

```hal
# Spindle yön + soğutma
net spindle-cw   => liteec.gpio-out-04
net spindle-ccw  => liteec.gpio-out-05
net coolant      => liteec.gpio-out-06
```

## Test

```bash
# GPIO echo testi (tanımlı olmayan giriş pinleri)
./script/test_araclari/gpio_echo_test.py
```
