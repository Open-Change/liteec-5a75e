# Katkı Rehberi

`liteec-5a75e` projesine katkıda bulunmak istediğiniz için teşekkürler.

## Nasıl katkıda bulunabilirsiniz?

| Tür | Yol |
|---|---|
| **Hata bildirimi** | [Issue açın](../../issues/new?template=bug_report.md) |
| **Özellik isteği** | [Issue açın](../../issues/new?template=feature_request.md) |
| **Kod katkısı** | Fork → branch → PR |
| **Doküman düzeltmesi** | Fork → branch → PR (en kolay başlangıç) |

## Geliştirme ortamı

```bash
git clone https://github.com/Open-Change/liteec-5a75e.git
cd liteec-5a75e
./script/install.sh --check      # ortam kontrolü
```

## Kod kuralları

### Genel

- **Dil:** kod + yorumlar İngilizce/Türkçe karışık olabilir; dokümanlar Türkçe
- **Satır uzunluğu:** 100 karakteri geçmesin
- **Commit mesajı:** `alan: kısa açıklama` (örn. `pin: uart tx j8:6 -> j8:0`)

### Python (`script/*.py`, `src/liteethercat/*.py`)

- Python 3.10+ uyumlu
- `python3 -m py_compile` hatasız olmalı
- Yeni script'ler `#!/usr/bin/env python3` ile başlasın

### Bash (`script/*.sh`)

- `set -u` kullanın
- `bash -n` hatasız olmalı
- Çalıştırma izni verin: `chmod +x script/yeni.sh`
- Türkçe karakter yok (ASCII) — terminal uyumluluğu için

### C / HAL bileşeni (`src/liteec.comp`)

- `halcompile` ile derlenmeli: `./script/build_liteec_ecrt.sh`
- PDO haritası **tek doğru kaynak**: `src/include/liteec_pdo.h`
- PDO değişikliği yaparsanız `docs/moduller/*.md` ve `config/ethercat-slave.xml`
  dosyalarını da güncelleyin

### Dokümanlar (`docs/*.md`)

- LiteX-CNC yapısını izleyin: `Overview → Connections → Modules → Examples → Installation`
- İç bağlantılar geçerli olmalı: `python3 script/check_links.py`
- Yeni modül eklenirse `docs/moduller/` altına dosya + `docs/index.md` satırı

## Pull Request kontrol listesi

- [ ] `python3 script/check_links.py` → PASS
- [ ] `python3 -m py_compile script/*.py` → hatasız
- [ ] `bash -n script/*.sh` → hatasız
- [ ] `python3 script/pin_json_check.py config/pin.json` → PASS
- [ ] Değişiklik `CHANGELOG.md`'ye eklendi
- [ ] Donanımda test edildiyse ölçüm sonuçları PR açıklamasına yazıldı

## Donanım testi

Donanım gerektiren değişikliklerde (bitstream, pin, PDO) lütfen PR
açıklamasına şunları ekleyin:

| Alan | Örnek |
|---|---|
| Kart | Colorlight 5A-75E v6.0 |
| Bitstream | `pin_seed3_20270101_3bda0886.bit` |
| `op-state` | 27 |
| `wkc` | 1 |
| Test | `uart_A_test.py` PASS=4 FAIL=1 |

## Lisans

Katkılarınız **GPL-3.0** lisansı altında yayınlanır (bkz. [LICENSE](LICENSE)).
