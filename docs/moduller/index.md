# Modüller

Firmware modülleri `config/pin.json` içinde tanımlanır. Her modülün
PDO'daki yeri sabittir; `pin.json` yalnızca **fiziksel pin yerini** belirler.

| Modül | Kanal | PDO alanı | HAL öneki | Dosya |
|---|---|---|---|---|
| **Watchdog** | 1 | `control_word` bit0/1 | `liteec.slave-wd-counter` | [watchdog.md](watchdog.md) |
| **GPIO** | 62 pin | `gpio_out` 48 bit · `gpio_in` 48 bit | `liteec.gpio-out-NN` / `gpio-in-NN` | [gpio.md](gpio.md) |
| **PWM** | 5 | `pwm_duty[0..4]` 16 bit | `liteec.pwm-0N-*` / `spindle-0-*` | [pwm.md](pwm.md) |
| **StepGen** | 4 | `step_cmd[0..3]` 32 bit | `liteec.axis-0N-*` / `step-0N-*` | [stepgen.md](stepgen.md) |
| **Encoder** | 4 | `enc_count[0..3]` 32 bit | `liteec.enc-0N-*` | [encoder.md](encoder.md) |
| **UART** | 1 | — (PDO dışı) | — | [uart.md](uart.md) |

## Ortak PDO alanları

| Alan | Bayt | Bit | Açıklama |
|---|---|---|---|
| `control_word` | 0..1 | 16 | `WD_ENABLE` bit0 · `WD_RESET` bit1 · `GLOBAL_EN` bit2 |
| `pwm_enable` | 18 | 8 | bit0..4 = PWM kanal 0..4 enable |
| `step_enable` | 19 | 8 | bit0..3 = eksen 0..3 enable |
| `dir` | 20..21 | 16 | bit0..3 step yönü · bit4..8 PWM yönü |
| `pulse` | 22..23 | 16 | bit0..3 step pulse · bit4..8 PWM pulse |
| `enc_ctrl` | 40..41 | 16 | bit0..3 reset · bit4..7 index_en · bit8..11 real_sel |
| `pwm_invert` | 42 | 8 | bit0..4 = PWM kanal 0..4 invert |

## Durum pinleri (tüm modüller için ortak)

| Pin | Tip | Açıklama |
|---|---|---|
| `liteec.connected` | bit | Slave bağlı ve veri akıyor |
| `liteec.error` | bit | Watchdog timeout VEYA AL state ≠ OP VEYA online değil |
| `liteec.op-state` | u32 | TxPDO `status_word` (27 = 0x1B OP) |
| `liteec.wkc` | u32 | Working counter (sabit 1) |
| `liteec.slave-al-state` | u32 | 1=INIT 2=PREOP 4=SAFEOP 8=OP |
| `liteec.cycle-count` | u32 | Servo çevrim sayacı (1 kHz) |
| `liteec.slave-wd-counter` | u32 | FPGA PDI watchdog sayacı (16-bit, ~65 s'de wrap) |
| `liteec.user-led` | bit | T6 (aktif düşük) — watchdog OK iken blink |
| `liteec.reset-in` | bit | R7 (aktif düşük) — bağlı değil |

## Parametreler

| Param | Varsayılan | Açıklama |
|---|---|---|
| `liteec.watchdog-timeout-ms` | 15 | Watchdog zaman aşımı (0 → 100) |
| `liteec.led-blink-period-ms` | 1000 | User LED blink periyodu |
| `liteec.sim-loopback` | 0 | 1 = sim backend'de `gpio_in = gpio_out` |

## Fonksiyonlar

| Fonksiyon | Thread | Açıklama |
|---|---|---|
| `liteec.read` | servo-thread | ecrt receive + domain process + watchdog + AL state + TxPDO → HAL |
| `liteec.write` | servo-thread | HAL → RxPDO + domain queue + ecrt send |
