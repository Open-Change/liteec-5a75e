# Örnekler

## 1. Minimal yapılandırma (sadece GPIO)

```json
{
  "board_name": "simple_5a-75e",
  "board_type": "5A-75E v6.0",
  "clock_frequency": 50000000,
  "ethphy": { "tx_delay": 0 },
  "etherbone": {
    "ip_address": "192.168.0.50",
    "mac_address": "0x10e2d5000000"
  },
  "watchdog": { "pin": "j12:0" },
  "modules": [
    {
      "module_type": "gpio",
      "instances": [
        { "direction": "in",  "pin": "j12:1" },
        { "direction": "in",  "pin": "j12:2" },
        { "direction": "out", "pin": "j3:0" },
        { "direction": "out", "pin": "j3:1" }
      ]
    }
  ]
}
```

> Bu, LiteX-CNC'nin `examples/5a-75e_simple.json` yapısıdır. Bizim
> projede PDO/HAL sabit olduğu için `pin.json` yalnızca pin yerlerini
> tanımlar (bkz. [pin-json.md](pin-json.md)).

## 2. Bu projenin `pin.json` yapısı

```json
{
  "_meta": { "kart": "Colorlight 5A-75E", "revision": "6.0" },
  "pwm": [
    { "index": 0, "name": "spindle", "pwm": "j1:0", "dir": "j1:1" }
  ],
  "stepgen": [
    { "index": 0, "axis": "X", "step": "j6:1", "dir": "j6:2" }
  ],
  "encoder": [
    { "index": 0, "name": "enc-motor-00", "a": "j9:0", "b": "j9:1", "z": "j9:2" }
  ],
  "uart": {
    "serial_term": {
      "tx": "j8:0","rx": "j16:0","baud": 9600,"note": "duz UART 8N1" },
    "uartbone": {
      "tx": "j8:0","rx": "j16:0","baud": 921600,"note": "AYNI pinler"}
  },
  "gpio": [
    { "index": 4, "name": "spindle-cw", "pin": "j1:2", "dir": "out" }
  ]
}
```

Tam dosya: [`config/pin.json`](../config/pin.json)

## 3. HAL bağlantısı (eksen zinciri)

```hal
loadrt liteec
addf liteec.read  servo-thread
addf motion-command-handler servo-thread
addf motion-controller servo-thread
addf pid.x.do-pid-calcs servo-thread
addf pid.y.do-pid-calcs servo-thread
addf pid.z.do-pid-calcs servo-thread
addf pid.a.do-pid-calcs servo-thread
addf liteec.write servo-thread

setp liteec.watchdog-timeout-ms 15
setp liteec.sim-loopback 0
setp liteec.led-blink-period-ms 1000

# Eksen parametreleri (ini'den)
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

## 4. E-stop zinciri

```hal
# iocontrol.0.user-enable-out AND ecat-ok -> iocontrol.0.emc-enable-in
net ecat-ok <= liteec.connected
```

| Pin | Görev |
|---|---|
| `halui.estop.reset` | `iocontrol.0.user-reset` (estop temizle) |
| `halui.machine.on` | `iocontrol.0.user-enable-out` (enable ver) |

## 5. MDI ile hareket testi

```python
import time, linuxcnc

s = linuxcnc.stat(); c = linuxcnc.command()
c.mode(linuxcnc.MODE_MDI); time.sleep(0.5)

for hedef in (5.0, 0.0):
    c.mdi("G1 G53 X%.1f F600" % hedef); time.sleep(0.3)
    t0 = time.time()
    while time.time() - t0 < 30:
        s.poll()
        if s.interp_state == linuxcnc.INTERP_IDLE: break
        time.sleep(0.2)
    s.poll()
    print("X=%.4f  joint-fb=%.4f" % (s.position[0], s.joint_position[0]))
```

## 6. UART echo testi

```bash
python3 script/test_araclari/uart_A_test.py
```

```
[1/5] GONDERILDI 0x41  (TX hatti: P7/j8:0)
      ECHO 0x41 ('A')  6.8 ms sonra  -> PASS
SONUC: PASS=4 FAIL=1 (toplam 5)
```

## 7. Watchdog duyarlılık testi

```bash
./script/test_araclari/wd_sens_test.py
```

> ⚠️ Bu test sistemi **PREOP**'a düşürür. En son yapılır; kurtarma için
> `./script/restart_linuxcnc.sh`.

## 8. Kararlılık testi

```bash
./script/test_araclari/stability10.sh    # 10 dk
./script/test_araclari/stability30.sh    # 30 dk
```

Ölçüm (2027-01-01, 10 dk): `op-state` **600/600 = 27** · ortalama
**999.94 Hz** · Tx errors **0** · Lost frames **0** · Frame loss **0.0%**.
