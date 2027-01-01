# src/ — Kaynak kod

## HAL bileşeni (LinuxCNC sürücüsü)

| Dosya | Açıklama |
|---|---|
| `liteec.comp` | **Ana kaynak** — `liteec` HAL bileşeni (LinuxCNC `halcompile` girdisi) |
| `liteec.c` | `halcompile` tarafından üretilen C kodu |
| `liteec_sim.c` | Simülasyon backend'i (`sim-loopback=1`) |
| `serialterm.comp` | UART terminal bileşeni (kaynak) |
| `serialterm.c` | Üretilen C kodu |

Derleme:

```bash
./script/build_liteec_ecrt.sh      # src/liteec.comp -> liteec.so
```

## `include/` — Başlık dosyaları

| Dosya | Açıklama |
|---|---|
| `liteec_pdo.h` | **PDO haritası** (tek doğru kaynak) — RxPDO/TxPDO alanları, offset'ler |
| `liteec_core.h` | Çekirdek tanımlar (durum, sabitler) |
| `liteec_config.h` | Derleme yapılandırması |

## `liteethercat/` — FPGA gateware (LiteX/Migen)

| Dosya | Açıklama |
|---|---|
| `ethercat_soc.py` | **SoC üst seviye** — `--build` girişi |
| `ethercat_top.py` | Top modül |
| `ethercat_pdi.py` | Process Data Interface (PDO ↔ FPGA) |
| `ethercat_sii.py` | SII (EEPROM kimlik) üretimi |
| `ethercat_sm.py` | SyncManager |
| `ethercat_fmmu.py` | FMMU |
| `ethercat_al.py` | Application Layer state machine |
| `ethercat_dl_router.py` | Data Link router |
| `ethercat_pu.py` | Processing Unit |
| `ethercat_registers.py` | Register haritası |
| `ethercat_memory.py` | Bellek |
| `ethercat_pwm.py` | PWM modülü |
| `ethercat_stepgen.py` | StepGen modülü |
| `ethercat_const.py` | Sabitler |
| `ethercat_forwarder_cdc.py` | CDC forwarder |
| `colorlight_phy_init.py` | PHY başlatma (Colorlight) |
| `fcs_replacer.py` | FCS değiştirici |

Derleme:

```bash
./script/build_pin_json.sh config/pin.json --build
```

## Kaynak → çıktı akışı

```
config/pin.json
      │
      ├─ script/pin_json_check.py      (doğrula)
      ├─ script/gen_pin_tables.py      (pin tabloları)
      │
      ▼
src/liteethercat/ethercat_soc.py --build
      │
      ├─ yosys + nextpnr-ecp5
      ▼
build/<pin>_seed3_<tarih>_<md5>.bit
      │
      ├─ script/flash_bitstream.sh     (karta yükle)
      ▼
FPGA (SRAM)
      │
      ├─ src/liteec.comp → liteec.so   (HAL bileşeni)
      ▼
LinuxCNC (config/ethercat.hal)
```
