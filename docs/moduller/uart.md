# UART

PDO dışı seri haberleşme. İki mod vardır: **`serial_term`** (düz UART,
echo) ve **`uartbone`** (Etherbone köprüsü, 921600 baud).

## Yapılandırma

```json
"uart": {
  "serial_term": {
    "tx": "j8:0","rx": "j16:0","baud": 9600,
    "note": "j8:0 (OUTPUT) / j16:0 (INPUT) - duz UART 8N1, echo + '?'->'O'" },
  "uartbone": {
    "tx": "j8:0","rx": "j16:0","baud": 921600,
    "note": "AYNI pinler -> SERIAL_TERM ile ayni anda ACILAMAZ (ValueError)"}
}
```

| Alan | Açıklama |
|---|---|
| `tx` | TX pini (OUTPUT buffer — `J1..J8`) |
| `rx` | RX pini (INPUT buffer — `J9..J16`) |
| `baud` | Baud hızı |
| `note` | Açıklama |

> **⚠️ ÖNEMLİ:** `serial_term` ve `uartbone` **aynı pinleri** kullanır.
> İkisi **aynı anda açılamaz** — derleme `ValueError` verir. Birini seçin.

## Modlar

| Mod | Baud | Davranış | Derleme değişkeni |
|---|---|---|---|
| `serial_term` | 9600 | Echo + `'?'` → `'O'` | `SERIAL_TERM_ENABLE=1` |
| `uartbone` | 921600 | Etherbone köprüsü (register erişimi) | `UARTBONE_ENABLE=1` |

## Pin yerleşimi

| Sinyal | Pin | Konnektör |
|---|---|---|
| TX | `j8:0` | J8 pin 0 (P7) |
| RX | `j16:0` | J16 pin 0 (G14) |

> **NOT:** TX pini 2027-01-01'de `j8:6` (M9) → **`j8:0` (P7)** olarak
> değiştirildi. Eski `output21` GPIO kaydı bu pin için silindi.

## Test

```bash
# UART echo testi (9600 8N1, 5 deneme)
python3 script/test_araclari/uart_A_test.py
```

Beklenen çıktı:

```
[1/5] GONDERILDI 0x41  (TX hatti: P7/j8:0)
      ECHO 0x41 ('A')  6.8 ms sonra  -> PASS
...
SONUC: PASS=4 FAIL=1 (toplam 5)
```

> **NOT:** İlk okuma bayat olabilir (`0x73` = `'s'`). 2..5 arası okumalar
> `0x41` (`'A'`) döner. Bu bilinen bir ilk-okuma artefaktıdır.

## Sorun giderme

| Belirti | Neden | Çözüm |
|---|---|---|
| Echo gelmiyor | RX/TX ters bağlı | Kabloları çaprazla |
| Echo gelmiyor | GND ortak değil | GND'yi ortakla |
| Echo gelmiyor | Baud farklı | 9600 olduğunu doğrula |
| Echo gelmiyor | Yanlış bitstream | `SERIAL_TERM_ENABLE=1` ile derlenmiş olmalı (UARTBone'da echo yok) |
| Bozuk karakter | Direnç bölücü yok | FPGA RX eşiği için bölücü ekle |
