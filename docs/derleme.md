# Derleme ve Flash

## 1. Tek komut (önerilen)

```bash
./script/build_pin_json.sh config/pin.json --build
```

Script sırayla şunları yapar:

| # | Adım | Süre |
|---|---|---|
| 1 | `pin_json_check` (FAIL → **DUR**) | ~2 s |
| 2 | `pin_inventory_sync` + `gen_pin_tables --write/--check` | ~2 s |
| 3 | venv + oss-cad-suite PATH + zorunlu env | — |
| 4 | `python3 ethercat_soc.py --build` | ~26 dk |
| 5 | Timing FINAL + bitstream arşivi + flash hatırlatması | — |

### Seçenekler

| Komut | Ne yapar |
|---|---|
| `./script/build_pin_json.sh` | `config/pin.json` + derle (varsayılan) |
| `./script/build_pin_json.sh config/pin.json --check` | **Sadece doğrula** (~2 s) |
| `./script/build_pin_json.sh config/pin.json --build` | Doğrula + derle |
| `./script/build_pin_json.sh baska.json --build` | Başka yapılandırma |
| `./script/build_pin_json.sh --no-sync ...` | Senkronizasyonu atla |

## 2. Zorunlu ortam değişkenleri

```bash
export PHY_1000M=1
export FIFO_DEPTH=1024          # ZORUNLU — takılmayı önler
export DEBUG_PINS_ENABLE=0
export NEXTPNR_SEED=3
export SERIAL_TERM_ENABLE=1
export UARTBONE_ENABLE=0        # SERIAL_TERM ile aynı pinler!
export PIN_JSON=config/pin.json
```

## 3. Elle derleme

```bash
cd liteethercat
source /home/tevfik/Masaüstü/litex/litex134/venv/bin/activate
export PATH=/home/tevfik/toolchain/oss-cad-suite/bin:$PATH
python3 ethercat_soc.py --build
```

## 4. Timing hedefi

| Saat | Hedef | Ölçüm (2027-01-01) |
|---|---|---|
| `eth_clocks0_rx` | ≥ 125 MHz | **128.37 MHz** ✅ |
| `crg_clkout` | ≥ 20 MHz | **30.95 MHz** ✅ |

> **NOT:** Placement sonrası ara rapor FAIL gösterebilir (ör. 121.21 MHz).
> **Routing sonrası FINAL PASS** olmalıdır.

## 5. Kaynak kullanımı (2027-01-01)

| Kaynak | Kullanım |
|---|---|
| TRELLIS_IO | 122/197 (61%) |
| TRELLIS_COMB | 14264/24288 (58%) |
| TRELLIS_FF | 3465/24288 (14%) |
| DP16KD | 11/56 (19%) |
| EHXPLLL | 1/2 (50%) |

## 6. Bitstream arşivi

Derleme sonunda otomatik olarak arşivlenir:

```
build/<pin>_seed3_<tarih>_<md5>.bit
```

Örnek: `build/pin_seed3_20270101_3bda0886.bit` (318602 B,
md5 `3bda0886e9bf6aefdb64782ac90d710a`).

## 7. Flash (SRAM)

```bash
openFPGALoader -c dirtyJtag --freq 500000 build/<bitstream>.bit
```

| Kural | Açıklama |
|---|---|
| **Frekans** | `--freq 500000` **ZORUNLU** (10 MHz → `fails to open device`) |
| **Mod** | SRAM (geçici) — güç kesilince silinir |
| **Master** | Flash'tan **önce durdurulmalı** (`ec_* == 0`) |

### Temiz flash sırası (ZORUNLU)

```bash
# 1) LinuxCNC kapat
pkill -TERM -f 'linuxcnc.*ethercat\.ini'; sleep 4
pkill -KILL -f 'linuxcnc.*ethercat\.ini'
pkill -KILL -f 'linuxcncsvr'; pkill -KILL -f 'halui'
pkill -KILL -f 'milltask'; pkill -KILL -f rtapi_app
rm -f /tmp/linuxcnc.lock

# 2) HAL temizle
halcmd -s stop; halcmd -s unload all; realtime stop

# 3) Master durdur + DOĞRULA
echo REDACTED | sudo -S /usr/sbin/ethercatctl stop
lsmod | grep -c '^ec_'          # 0 olmalı

# 4) Flash
openFPGALoader -c dirtyJtag --freq 500000 build/<bitstream>.bit

# 5) Master başlat + slave'i doğrula
echo REDACTED | sudo -S /usr/sbin/ethercatctl start; sleep 12
ethercat slaves                 # "0 0:0 PREOP + 0xdeadbabe:0x00000001"

# 6) LinuxCNC
./script/restart_linuxcnc.sh
```

> **⚠️ Master çalışırken flash yapmayın** — slave görünmez (`Rx frames: 0`).

## 8. Doğrulama

```bash
halcmd -s getp liteec.op-state        # 27 = OP
halcmd -s getp liteec.connected       # TRUE
halcmd -s getp liteec.wkc             # 1
halcmd -s getp liteec.slave-al-state  # 8 = OP
halcmd -s getp halui.machine.is-on    # TRUE
```

## 9. Regresyon testleri

```bash
python3 -m pytest tests/ -q            # 181 passed
python3 tools/liteec_check.py all      # PASS=44 FAIL=0 WARN=1 INFO=11
python3 script/pin_json_check.py config/pin.json   # PASS=102 FAIL=0
```
