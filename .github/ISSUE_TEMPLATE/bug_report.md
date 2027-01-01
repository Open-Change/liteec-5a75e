---
name: Hata bildirimi
about: Bir sorun bildirin (donanım, firmware, sürücü, doküman)
title: '[BUG] '
labels: bug
assignees: ''
---

## Belirti

<!-- Ne oldu? Kısa ve net açıklama -->

## Beklenen davranış

<!-- Ne olmasını bekliyordunuz? -->

## Yeniden üretme adımları

1.
2.
3.

## Ortam

| | |
|---|---|
| Kart | Colorlight 5A-75E v6.0 |
| Bitstream | `pin_seed3_20270101_3bda0886.bit` |
| LinuxCNC | 2.9.x |
| Kernel | 6.12.x-rt |
| EtherCAT master | IgH 1.5.x |

## Durum çıktıları

```bash
# halcmd -s getp liteec.op-state
# halcmd -s getp liteec.connected
# halcmd -s getp liteec.wkc
# ethercat slaves
# ethercat master
```

```
<çıktıları buraya yapıştırın>
```

## Log / hata mesajı

```
<varsa hata mesajı>
```

## Ek bilgi

<!-- Ekran görüntüsü, dmesg çıktısı, ilgili doküman bağlantısı -->
