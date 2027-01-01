# Bağlantılar

## 1. Ethernet (EtherCAT)

| | |
|---|---|
| Arayüz | `enp3s0` (master'ın sahiplendiği NIC) |
| MAC | `bc:5f:f4:ce:5f:bd` |
| Hız | 100 Mbit/s (MII) |
| Çekirdek modülü | `ec_master` + `ec_r8169` |

Master çalışırken NIC normal ağ trafiğine kapalıdır (`ip link` listesinde
görünmez). Master durdurulunca NIC geri gelir.

```bash
# Master durumu
ethercat master

# Beklenen (OP):
#   Phase: Operation
#   Active: yes
#   Slaves: 1
#   Main: bc:5f:f4:ce:5f:bd (attached)
#     Link: UP
#     Tx frames: 183480
#     Rx frames: 183479      <- Rx = 0 ise slave cevap vermiyor
```

> **KRİTİK:** `Rx frames: 0` ise FPGA EtherCAT paketlerine cevap vermiyor
> demektir. En sık nedeni **bitstream'in SRAM'de olmaması** (FPGA reset veya
> güç kesintisi). Bitstream'i yeniden yükleyin.

## 2. JTAG (programlama)

| | |
|---|---|
| Programlayıcı | DirtyJTAG (`1209:c0ca`) |
| Komut | `openFPGALoader -c dirtyJtag --freq 500000 <bit> <bitstream>` |
| Frekans | **500 kHz ZORUNLU** (10 MHz → `fails to open device`) |
| Mod | SRAM (geçici) — güç kesilince silinir |

```bash
# Cihaz görünüyor mu?
lsusb | grep 1209

# Yükle
openFPGALoader -c dirtyJtag --freq 500000 build/<bitstream>.bit
```

Beklenen çıktı:

```
Jtag frequency : requested 500000Hz -> real 500000Hz
SRAM erase: DONE
Loading: [==================================================] 100.00%
Done
Disable configuration: DONE
```

> **NOT:** USB JTAG kopabilir (`fails to open device`). `dmesg` içinde
> `USB disconnect` / `new full-speed USB device` görünür; 1-2 s sonra tekrar
> deneyin.

## 3. Pin kuralları

| Kural | Açıklama |
|---|---|
| **Yazım** | Konnektör pini (`j1:0`, `j8:6`) — tercih edilen. FPGA ball adı (`C4`, `M9`) da kabul edilir. |
| **TX/çıkış** | `J1..J8` (OUTPUT buffer) |
| **RX/giriş** | `J9..J16` (INPUT buffer) |
| **Çakışma** | Aynı pin iki modülde kullanılamaz (`pin_json_check` FAIL verir) |
| **Shared bus** | `j1:7..j1:14` HUB75 shared bus — kullanılamaz |

## 4. Konnektörler

| Konnektör | Kullanım |
|---|---|
| `J1` | PWM 0 (spindle) + GPIO (spindle-cw/ccw/coolant) |
| `J2` | PWM 1 (Z ekseni) |
| `J3`, `J4` | PWM 2, 3 (serbest) |
| `J5` | PWM 4 (yedek) |
| `J6` | StepGen X, Y |
| `J7` | StepGen Z, A |
| `J8` | UART TX (`j8:0`) |
| `J9..J12` | Encoder 0..3 (A/B/Z) |
| `J16` | UART RX (`j16:0`) |

## 5. Slave kimliği

| Alan | Değer |
|---|---|
| Vendor ID | `0xdeadbabe` |
| Product code | `0x00000001` |
| Revision | `0x00c0ffee` |
| Serial | `0x00000000` |

## 6. SyncManager yapılandırması

| SM | PhysAddr | Boyut | Control | Yön | İçerik |
|---|---|---|---|---|---|
| SM0 | `0x1000` | 128 | `0x26` | OUT | Mailbox RX (CoE) |
| SM1 | `0x1080` | 128 | `0x22` | IN | Mailbox TX (CoE) |
| SM2 | `0x1100` | 64 | `0x64` | OUT | RxPDO `0x1600` |
| SM3 | `0x1180` | 64 | `0x20` | IN | TxPDO `0x1a00` |

Domain 0: **128 byte** (64 RxPDO + 64 TxPDO), WorkingCounter **1/3**.

Kullanılan boyutlar: RxPDO **43 byte**, TxPDO **42 byte**
(SII: `SM2_SIZE=0x2B`, `SM3_SIZE=0x2A`).
