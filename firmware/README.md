# firmware/ — En son denenen (doğrulanmış) binary'ler

Bu dizin, **en son deneme yapılan ve doğrulanan** bitstream + HAL bileşenini
içerir. Kartı hemen çalıştırmak isteyen bu dosyaları kullanabilir.

## İçerik

| Dosya | Boyut | MD5 | Açıklama |
|---|---|---|---|
| `pin_seed3_20270101_3bda0886.bit` | 318602 B | `3bda0886e9bf6aefdb64782ac90d710a` | FPGA bitstream (SRAM) |
| `liteec.so` | 86208 B | `db8b9023e22d30ec888c88190a6ce5a7` | LinuxCNC HAL bileşeni |

## Bitstream bilgisi

| | |
|---|---|
| **Derleme** | 2027-01-01 13:34 (26 dk 13 s, rc=0) |
| **Kaynak** | `config/pin.json` (uart tx **j8:0 / P7**, gpio 62 kayıt) |
| **Timing FINAL** | `eth_clocks0_rx` **128.37 MHz** · `crg_clkout` **30.95 MHz** — PASS |
| **Kaynak kullanımı** | IO 122/197 · COMB 14264/24288 · FF 3465/24288 · DP16KD 11/56 |
| **Flash** | 2027-01-01 17:21 — 100.00% Done, EXIT=0 (500 kHz) |
| **UART** | `SERIAL_TERM_ENABLE=1` (echo + `'?'` → `'O'`), TX **P7/j8:0** |

## HAL bileşeni bilgisi

| | |
|---|---|
| **Kaynak** | `src/liteec.comp` |
| **Derleme** | 2026-12-27 20:43 |
| **Pin sayısı** | 182 pin + 125 param (2 fonksiyon: `liteec.read`, `liteec.write`) |

## Kullanım

### 1. Bitstream'i karta yükle (SRAM)

```bash
openFPGALoader -c dirtyJtag --freq 500000 firmware/pin_seed3_20270101_3bda0886.bit
```

> ⚠️ `--freq 500000` **ZORUNLU** (10 MHz → `fails to open device`).
> ⚠️ Master **durdurulmuş** olmalı (`lsmod | grep -c '^ec_'` → 0).

### 2. HAL bileşenini yerine koy

```bash
cp firmware/liteec.so ../src/liteec.so        # veya LinuxCNC modül dizinine
```

### 3. Master + LinuxCNC başlat

```bash
./script/restart_linuxcnc.sh
```

### 4. Doğrula

```bash
halcmd -s getp liteec.op-state        # 27 = OP
halcmd -s getp liteec.connected       # TRUE
halcmd -s getp liteec.wkc             # 1
halcmd -s getp halui.machine.is-on    # TRUE
```

## Doğrulama sonuçları (bu binary'lerle)

| Test | Sonuç |
|---|---|
| Slave durumu | `0 0:0 OP + 0xdeadbabe:0x00000001` |
| Master | Phase: Operation · Active: yes · Slaves: 1 |
| `op-state` | **27** · `wkc` **1** · `al-state` **8** · `error` FALSE |
| `machine.is-on` | **TRUE** · `estop.is-activated` FALSE |
| 4 eksen `amp-enable-out` | **TRUE** (4/4) |
| UART echo (`uart_A_test.py`) | PASS=4 FAIL=1 (TX **P7/j8:0**) |
| Hareket `G1 G53 X5 F600` | pos-cmd **5.0000** · joint-fb **5.0000** |
| Kararlılık (10 dk) | `op-state` 600/600 = 27 · ortalama **999.94 Hz** |
| Master T1 | Tx errors **0** · Lost frames **0** · Frame loss **0.0%** |

## ⚠️ Önemli notlar

- Bitstream **SRAM**'e yüklenir (kalıcı SPI flash'a değil). FPGA reset veya
  güç kesintisinde **yeniden yüklenmelidir**.
- Master çalışırken flash **yapmayın** — slave görünmez (`Rx frames: 0`).
- ICMP responder yok — `ping` yanıt vermez (EtherCAT çalışır).
- Bu dosyalar `build/` ve `src/` dizinlerinden kopyalanmıştır; kaynak
  doğrulama için `md5sum` karşılaştırması yapılabilir.
