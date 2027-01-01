# Encoder

4 kanal A/B/Z encoder sayacı. Her kanal **sanal** (stepgen geri beslemesi)
veya **gerçek** (A/B/Z pinleri) seçilebilir.

## Yapılandırma

```json
"encoder": [
  { "index": 0, "name": "enc-motor-00", "a": "j9:0",  "b": "j9:1",  "z": "j9:2",  "note": "j9:0 / j9:1 / j9:2" },
  { "index": 1, "name": "enc-motor-01", "a": "j10:0", "b": "j10:1", "z": "j10:2", "note": "j10:0 / j10:1 / j10:2" },
  { "index": 2, "name": "enc-motor-02", "a": "j11:0", "b": "j11:1", "z": "j11:2", "note": "j11:0 / j11:1 / j11:2" },
  { "index": 3, "name": "enc-motor-03", "a": "j12:0", "b": "j12:1", "z": "j12:2", "note": "j12:0 / j12:1 / j12:2" }
]
```

| Alan | Açıklama |
|---|---|
| `index` | 0..3 (eksen numarası) |
| `name` | Kanal adı |
| `a`, `b`, `z` | Encoder giriş pinleri (`J9..J16`) |

## PDO alanları

| Alan | Bayt | Bit | Açıklama |
|---|---|---|---|
| `enc_ctrl` | 40..41 | 16 | bit0..3 reset · bit4..7 index_en · bit8..11 real_sel |
| `enc_count[0..3]` | TxPDO | 32 | Encoder sayacı (işaretli) |

## HAL pinleri

| Pin | Tip | Yön | Açıklama |
|---|---|---|---|
| `liteec.enc-##-ctrl` | bit | IN | Sayacı sıfırla (PDO `enc_ctrl` bit0..3) |
| `liteec.enc-##-real-sel` | bit | IN | 0 = sanal (stepgen), 1 = gerçek A/B/Z (bit8..11) |
| `liteec.enc-##-count` | s32 | OUT | Encoder sayacı (TxPDO `enc_count`) |
| `liteec.enc-##-scale` | float | RW | count → birim ölçeği |

`##` = 00..03.

## Sanal / gerçek seçimi

| `real-sel` | Kaynak |
|---|---|
| `0` | Sanal — stepgen'in ürettiği pulse'lardan türetilir |
| `1` | Gerçek — `a`/`b`/`z` pinlerinden okunur |

> **NOT:** Gerçek (fiziksel) encoder testi **ertelendi** — encoder pinleri
> tanımlı, `real-sel=1` ile okunabilir, ancak fiziksel encoder bağlanmadı.

## Örnek HAL bağlantısı

```hal
# Sanal geri besleme (varsayılan)
setp liteec.enc-00-real-sel 0
net x-pos-fb <= liteec.axis-00-position-fb

# Gerçek encoder
setp liteec.enc-00-real-sel 1
net x-enc-count <= liteec.enc-00-count
```
