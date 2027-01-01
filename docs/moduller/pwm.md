# PWM

5 kanal PWM. Kanal 0 = **spindle**, kanal 1 = **Z ekseni**, kanal 2-3 serbest,
kanal 4 yedek.

## Yapılandırma

```json
"pwm": [
  { "index": 0, "name": "spindle",   "pwm": "j1:0", "dir": "j1:1", "note": "j1:0 / j1:1 (HUB75 pin 1/2)" },
  { "index": 1, "name": "z-ekseni",  "pwm": "j2:0", "dir": "j2:1", "note": "j2:0 / j2:1 (FoXCNC pwm1_input)" },
  { "index": 2, "name": "serbest-2", "pwm": "j3:0", "dir": "j3:1", "note": "j3:0 / j3:1" },
  { "index": 3, "name": "serbest-3", "pwm": "j4:0", "dir": "j4:1", "note": "j4:0 / j4:1" },
  { "index": 4, "name": "yedek",     "pwm": "j5:0", "dir": "j5:1", "note": "j5:0 / j5:1" }
]
```

| Alan | Açıklama |
|---|---|
| `index` | 0..4 (PDO `pwm_duty[index]`) |
| `name` | Kanal adı |
| `pwm` | PWM çıkış pini |
| `dir` | Yön çıkış pini |

## PDO alanları

| Alan | Bayt | Bit | Açıklama |
|---|---|---|---|
| `pwm_duty[0]` | 8..9 | 16 | Kanal 0 = spindle (0..10000) |
| `pwm_duty[1]` | 10..11 | 16 | Kanal 1 = Z ekseni |
| `pwm_duty[2]` | 12..13 | 16 | Kanal 2 |
| `pwm_duty[3]` | 14..15 | 16 | Kanal 3 |
| `pwm_duty[4]` | 16..17 | 16 | Kanal 4 (yedek) |
| `pwm_enable` | 18 | 8 | bit0..4 = kanal 0..4 enable |
| `dir` | 20..21 | 16 | **bit4..8** = PWM yönü (kanal 0..4) |
| `pulse` | 22..23 | 16 | **bit4..8** = PWM pulse |
| `pwm_invert` | 42 | 8 | bit0..4 = kanal 0..4 invert |

## HAL pinleri

### Genel (kanal `##` = 01..04)

| Pin | Tip | Yön | Açıklama |
|---|---|---|---|
| `liteec.pwm-##-enable` | bit | IN | Kanal enable |
| `liteec.pwm-##-duty` | float | IN | Duty komutu (kanal 1..4) |
| `liteec.pwm-##-dir` | bit | OUT | Yön (duty < 0 → 1) |
| `liteec.pwm-##-pwm` | float | OUT | PDO'ya giden duty oranı 0..1 |
| `liteec.pwm-##-scale` | float | RW | `duty = value × scale + offset` |
| `liteec.pwm-##-offset` | float | RW | Offset (0..10000 birimi) |
| `liteec.pwm-##-min-dc` | float | RW | Alt sınır (clamp) |
| `liteec.pwm-##-max-dc` | float | RW | Üst sınır (clamp; ≤0 → 10000) |
| `liteec.pwm-##-invert-output` | bit | RW | Çıkış tersleme |

### Spindle (kanal 0)

| Pin | Tip | Yön | Açıklama |
|---|---|---|---|
| `liteec.spindle-0-enable` | bit | IN | Spindle enable |
| `liteec.spindle-0-speed-cmd` | float | IN | **İşaretli** hız komutu (RPM) |
| `liteec.spindle-0-speed-fb` | float | OUT | duty/scale türetimi (gerçek geri besleme değil) |
| `liteec.spindle-0-pwm` | float | OUT | Duty oranı 0..1 |
| `liteec.spindle-0-dir` | bit | OUT | 0 = CW, 1 = CCW |
| `liteec.spindle-0-scale` | float | RW | RPM → duty (0.8333 = 12000 RPM → %100) |
| `liteec.spindle-0-offset` / `-min-dc` / `-max-dc` | float | RW | litexcnc uyumu |
| `liteec.spindle-0-invert-output` | bit | RW | PDO `pwm_invert` bit0 |

> **NOT:** Kanal 0 için `pwm-00-duty` **kullanılmaz** — spindle kendi
> `spindle-0-speed-cmd` pini üzerinden sürülür.

## Örnek HAL bağlantısı

```hal
# Spindle
net spindle-enable  => liteec.spindle-0-enable
net spindle-speed   => liteec.spindle-0-speed-cmd
setp liteec.spindle-0-scale 0.8333

# Z ekseni PWM (kanal 1)
net z-pwm-enable => liteec.pwm-01-enable
net z-pwm-duty   => liteec.pwm-01-duty
```
