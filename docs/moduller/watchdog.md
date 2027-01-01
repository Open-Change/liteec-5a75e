# Watchdog

Çevrimsel veri akışı kesildiğinde çıkışları güvenli duruma alan donanım
zamanlayıcısı.

## Yapılandırma

`pin.json` içinde ayrı bir bölüm **yoktur** — watchdog firmware'de sabittir.
Zaman aşımı HAL parametresi ile ayarlanır:

```hal
setp liteec.watchdog-timeout-ms 15
```

| Parametre | Varsayılan | Açıklama |
|---|---|---|
| `watchdog-timeout-ms` | 15 | Zaman aşımı (ms). `0` → varsayılan 100 ms |

## Kontrol bitleri (`control_word`, RxPDO bayt 0..1)

| Bit | Ad | Açıklama |
|---|---|---|
| 0 | `LITEEC_CW_WD_ENABLE` | Watchdog'u etkinleştir |
| 1 | `LITEEC_CW_WD_RESET` | Sayacı sıfırla |
| 2 | `LITEEC_CW_GLOBAL_EN` | Global enable |

## HAL pinleri

| Pin | Tip | Açıklama |
|---|---|---|
| `liteec.slave-wd-counter` | u32 | FPGA PDI watchdog sayacı (TxPDO `0x3030`) |
| `liteec.connected` | bit | Slave bağlı ve veri akıyor |
| `liteec.error` | bit | Watchdog timeout VEYA AL state ≠ OP |
| `liteec.user-led` | bit | Watchdog OK iken blink (T6, aktif düşük) |

## Davranış

- Master çevrimsel veri göndermeyi bırakırsa sayaç dolar → **watchdog
  timeout** → `liteec.error = TRUE`, `liteec.connected = FALSE`.
- `slave-wd-counter` 16-bit'tir; 1 kHz çevrimde **~65 s'de wrap** eder.
  `cycle-count` ile 1:1 artar (donanımda doğrulandı).
- Watchdog timeout sonrası slave **PREOP**'a düşer; kurtarma için
  `./script/restart_linuxcnc.sh`.

## Test

```bash
# Watchdog duyarlılık testi (sistemi PREOP'a düşürür — en son yapılır)
./script/test_araclari/wd_sens_test.py
```

Ölçüm (2027-01-01): 1500 ms → **3907 ms** sonra `connected = FALSE`.
