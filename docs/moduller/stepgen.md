# StepGen

4 eksen step/dir üreteci. FPGA içinde **hız modu** entegratörü çalışır:
master `step_cmd` (count/s) gönderir, FPGA pulse'ları üretir.

## Yapılandırma

```json
"stepgen": [
  { "index": 0, "axis": "X", "step": "j6:1", "dir": "j6:2", "note": "j6:1 / j6:2" },
  { "index": 1, "axis": "Y", "step": "j6:4", "dir": "j6:6", "note": "j6:4 / j6:6" },
  { "index": 2, "axis": "Z", "step": "j7:1", "dir": "j7:2", "note": "j7:1 / j7:2" },
  { "index": 3, "axis": "A", "step": "j7:5", "dir": "j7:6", "note": "j7:5 / j7:6" }
]
```

| Alan | Açıklama |
|---|---|
| `index` | 0..3 (eksen numarası) |
| `axis` | Eksen adı (X / Y / Z / A) |
| `step` | Step çıkış pini |
| `dir` | Yön çıkış pini |

## PDO alanları

| Alan | Bayt | Bit | Açıklama |
|---|---|---|---|
| `step_enable` | 19 | 8 | bit0..3 = eksen 0..3 enable |
| `dir` | 20..21 | 16 | bit0..3 = step yönü |
| `pulse` | 22..23 | 16 | bit0..3 = step pulse |
| `step_cmd[0]` | 24..27 | 32 | X — hız komutu (count/s) |
| `step_cmd[1]` | 28..31 | 32 | Y |
| `step_cmd[2]` | 32..35 | 32 | Z |
| `step_cmd[3]` | 36..39 | 32 | A |

## HAL pinleri

### Eksen pinleri (`##` = 00..03)

| Pin | Tip | Yön | Açıklama |
|---|---|---|---|
| `liteec.axis-##-position-cmd` | float | IN | Hedef konum (mm; `× scale` → count) |
| `liteec.axis-##-velocity-cmd` | float | IN | Hedef hız (mm/s; `× scale` → count/s) |
| `liteec.axis-##-enable` | bit | IN | Motor enable |
| `liteec.axis-##-index-enable` | bit | IN | Encoder index arama |
| `liteec.axis-##-position-fb` | float | OUT | Gerçek konum (count / scale → mm) |
| `liteec.axis-##-velocity-fb` | float | OUT | Gerçek hız (mm/s) |
| `liteec.axis-##-status` | u32 | OUT | Eksen durum baytı |

### Eksen parametreleri

| Param | Tip | Açıklama |
|---|---|---|
| `liteec.axis-##-scale` | float | count/mm (X=2000, Y=2000, Z=200, A=16000) |
| `liteec.axis-##-max-velocity` | float | mm/s |
| `liteec.axis-##-max-acceleration` | float | mm/s² |
| `liteec.axis-##-velocity-mode` | bit | 1 = hız modu (FPGA entegre eder) |
| `liteec.axis-##-invert` | bit | Eksen yönünü ters çevir |
| `liteec.axis-##-dirsetup` | u32 | ns — `[JOINT_x]DIRSETUP` |
| `liteec.axis-##-dirhold` | u32 | ns — `[JOINT_x]DIRHOLD` |
| `liteec.axis-##-steplen` | u32 | ns — `[JOINT_x]STEPLEN` (5000) |
| `liteec.axis-##-stepspace` | u32 | ns — `[JOINT_x]STEPSPACE` (5000) |
| `liteec.axis-##-step-scale` | float | count/birim — `[JOINT_x]STEP_SCALE` |

### StepGen pinleri

| Pin | Tip | Yön | Açıklama |
|---|---|---|---|
| `liteec.step-##-enable` | bit | IN | PDO `step_enable` bit ## |
| `liteec.step-##-dir` | bit | IN | PDO `dir` bit ## |
| `liteec.step-##-pulse` | bit | IN | PDO `pulse` bit ## |

## Örnek HAL bağlantısı

```hal
setp liteec.axis-00-scale            [JOINT_0]SCALE
setp liteec.axis-00-max-velocity     [JOINT_0]MAX_VELOCITY
setp liteec.axis-00-max-acceleration [JOINT_0]MAX_ACCELERATION
setp liteec.axis-00-velocity-mode    1
setp liteec.axis-00-dirsetup         [JOINT_0]DIRSETUP
setp liteec.axis-00-dirhold          [JOINT_0]DIRHOLD
setp liteec.axis-00-steplen          [JOINT_0]STEPLEN
setp liteec.axis-00-stepspace        [JOINT_0]STEPSPACE
setp liteec.axis-00-step-scale       [JOINT_0]STEP_SCALE
```

## Test

```bash
# Hareket testi (MDI ile G53)
python3 - <<'EOF'
import time, linuxcnc
s = linuxcnc.stat(); c = linuxcnc.command()
c.mode(linuxcnc.MODE_MDI); time.sleep(0.5)
c.mdi("G1 G53 X5 F600"); time.sleep(0.3)
t0 = time.time()
while time.time() - t0 < 30:
    s.poll()
    if s.interp_state == linuxcnc.INTERP_IDLE: break
    time.sleep(0.2)
s.poll()
print("X pos-cmd=%.4f joint-fb=%.4f" % (s.position[0], s.joint_position[0]))
EOF
```

Ölçüm (2027-01-01): `X5` → pos-cmd **5.0000**, joint-fb **5.0000** → `X0` → **0.0000**.
