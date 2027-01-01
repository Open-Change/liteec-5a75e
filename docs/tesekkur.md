# Teşekkür

Bu proje, aşağıdaki açık kaynak projelerin emeği üzerine kurulmuştur.
Hepsine teşekkür ederiz.

---

## B1. Ana temel

| | |
|---|---|
| **Proje** | liteethercat |
| **Adres** | https://github.com/romanetz/liteethercat |
| **Lisans** | GPL-3.0 |
| **Katkı** | Projenin **ana temeli** — EtherCAT slave firmware mimarisi, PDO yapısı ve LiteX tabanlı gateware yaklaşımı |

## B2. Pinler

| | |
|---|---|
| **Proje** | chubby75 (q3k) |
| **Adres** | https://github.com/q3k/chubby75 |
| **Katkı** | **Colorlight 5A-75E v6.0** pin haritası (konnektör ↔ FPGA ball) |

| | |
|---|---|
| **Proje** | chubby75 (cleverfox) |
| **Adres** | https://github.com/cleverfox/chubby75 |
| **Katkı** | `hardware_V8.2.md` — **kart V8.2** donanım dokümanı |

## B3. Kart

| | |
|---|---|
| **Proje** | litex-boards |
| **Adres** | https://github.com/litex-hub/litex-boards |
| **Katkı** | Colorlight 5A-75E kart tanımı (LiteX board platform) |

## B4. PHY

| | |
|---|---|
| **Proje** | LiteEth |
| **Adres** | https://github.com/enjoy-digital/liteeth |
| **Katkı** | Ethernet PHY / MAC çekirdeği (MII, 100 Mbit/s) |

## B5. Master

| | |
|---|---|
| **Proje** | IgH EtherCAT Master |
| **Adres** | https://gitlab.com/etherlab.org/ethercat |
| **Katkı** | Linux çekirdek EtherCAT master (`ec_master`, `ec_r8169`) |

## B6. lcec

| | |
|---|---|
| **Proje** | linuxcnc-ethercat |
| **Adres** | https://github.com/linuxcnc-ethercat/linuxcnc-ethercat |
| **Katkı** | LinuxCNC EtherCAT master bileşeni (`lcec`) — HAL yaklaşımı |

## B7. litexcnc

| | |
|---|---|
| **Proje** | LiteX-CNC |
| **Adres** | https://github.com/Peter-van-Tol/LiteX-CNC |
| **Doküman** | https://litex-cnc.readthedocs.io/en/stable/ |
| **Yerel** | `~/Masaüstü/litex/litex134/src/litexcnc` |
| **Katkı** | Modül kavramları (encoder, stepgen, gpio, pwm, serial, watchdog), HAL pin adlandırması, proje/doküman yapısı |

**Firmware modülleri** (`firmware/modules/`):

| Modül | Dosya |
|---|---|
| Encoder | `encoder.py` |
| StepGen | `stepgen.py` |
| GPIO | `gpio.py` |
| PWM | `pwm.py` |
| Serial | `serial.py` |
| Watchdog | `watchdog.py` — `firmware/watchdog.py` (modüller altında değil) |

**Yerel dizinler:**

```
/home/tevfik/Masaüstü/litex/litex134/src/litexcnc/driver/modules/
/home/tevfik/Masaüstü/litex/litex134/src/litexcnc/firmware/modules/
/home/tevfik/Masaüstü/litex/litex134/src/litexcnc/config/modules/
```

> **NOT:** `watchdog.py` bu depoda `firmware/watchdog.py` konumundadır
> (`firmware/modules/` altında değil). Sürücü tarafı: `driver/watchdog.c` +
> `driver/watchdog.h`; yapılandırma: `config/modules/watchdog.py`.

## B8. pktuart

| | |
|---|---|
| **Proje** | litexcnc_pktuart |
| **Adres** | https://github.com/antoxa-kylibin/litexcnc_pktuart.git |
| **Katkı** | Paket tabanlı UART (pktuart) desteği |

---

## Diğer

| Proje | Adres | Katkı |
|---|---|---|
| **LiteX** | https://github.com/enjoy-digital/litex | FPGA SoC altyapısı (Migen, LiteX) |
| **LinuxCNC** | https://linuxcnc.org/ | `liteec` HAL bileşeni, EtherCAT master |
| **OSS CAD Suite** | https://github.com/YosysHQ/oss-cad-suite-build | `yosys`, `nextpnr-ecp5`, `openFPGALoader` |
| **DirtyJTAG** | https://github.com/JeanTHOMAS/dirtyjtag | USB JTAG programlayıcı |

---

## Lisans notu

Bu proje **GPL-3.0** lisansı ile dağıtılır. Ana temel olan
[liteethercat](https://github.com/romanetz/liteethercat) da GPL-3.0'dır;
lisans uyumu korunmuştur. Ayrıntı: [LICENSE](../LICENSE)
