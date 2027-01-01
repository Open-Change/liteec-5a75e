# GitHub'a Yükleme — Adım Adım

Depo yerel olarak **hazır**: `git init` yapıldı, 3 commit var, 79 dosya
takip ediliyor, remote ayarlandı. GitHub tarafında **2 adım** kaldı.

| | Durum |
|---|---|
| Yerel git deposu | ✅ hazır (3 commit, 79 dosya, branch `main`) |
| Remote | ✅ `git@github.com:Open-Change/liteec-5a75e.git` |
| SSH anahtarı | ✅ üretildi (`~/.ssh/id_ed25519`) |
| GitHub'da depo | ❌ **henüz yok** |
| SSH anahtarı GitHub'da | ❌ **henüz eklenmedi** |

---

## ADIM 1 — GitHub'da boş depo oluştur

1. Tarayıcıda aç: **https://github.com/new**
   (veya GitHub → sağ üst `+` → **New repository**)

2. Formu şöyle doldur:

   | Alan | Değer |
   |---|---|
   | **Owner** | `Open-Change` |
   | **Repository name** | `liteec-5a75e` |
   | **Description** | `EtherCAT slave firmware + LinuxCNC driver for Colorlight 5A-75E (Lattice ECP5)` |
   | **Public / Private** | Size kalmış (öneri: **Public**) |
   | **Add a README file** | ⚠️ **İŞARETLEMEYİN** |
   | **Add .gitignore** | ⚠️ **None** (seçmeyin) |
   | **Choose a license** | ⚠️ **None** (seçmeyin) |

3. **Create repository** düğmesine bas.

> ⚠️ **Neden README/.gitignore/lisans seçmiyoruz?** Çünkü bunlar depoda
> zaten var. GitHub'da da oluşturulursa `git push` "rejected" hatası verir
> (uzak depoda olmayan commit'ler). Boş depo olmalı.

Sonuç: `https://github.com/Open-Change/liteec-5a75e` sayfası açılır ve
"Quick setup" ekranı görünür — **kapatabilirsiniz**, komutları biz vereceğiz.

---

## ADIM 2 — SSH anahtarını GitHub hesabına ekle

Anahtar makinede hazır. Public kısmı:

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGj8NSqO5W+sF8V3awdbh3CDgaK1BQ2mJV0bT+6bWzZQ takhisar@gmail.com
```

1. Tarayıcıda aç: **https://github.com/settings/keys**
   (veya GitHub → sağ üst profil resmi → **Settings** → sol menü **SSH and GPG keys**)

2. **New SSH key** düğmesine bas.

3. Formu doldur:

   | Alan | Değer |
   |---|---|
   | **Title** | `linuxcnc-5a75e` (herhangi bir ad) |
   | **Key type** | `Authentication Key` |
   | **Key** | Yukarıdaki `ssh-ed25519 AAAA...` satırının **tamamı** |

4. **Add SSH key** düğmesine bas. (GitHub parolanızı isteyebilir.)

> **Kopyalama ipucu:** Terminalde `cat ~/.ssh/id_ed25519.pub` yazıp çıkan
> satırı fare ile seçip kopyalayın. Satır sonundaki `takhisar@gmail.com`
> yorumu dahil olabilir — sorun değil.

---

## ADIM 3 — Yükle (push)

Terminalde:

```bash
cd /home/tevfik/Masaüstü/etherCatDosyalari
./script/push_github.sh --ssh
```

veya doğrudan:

```bash
cd /home/tevfik/Masaüstü/etherCatDosyalari
git push -u origin main
```

Beklenen çıktı:

```
Enumerating objects: 90, done.
...
To github.com:Open-Change/liteec-5a75e.git
 * [new branch]      main -> main
branch 'main' set up to track 'origin/main'.
```

---

## ADIM 4 — Doğrula

```bash
# Uzak depodaki commit'ler
git ls-remote origin

# Tarayıcıda
# https://github.com/Open-Change/liteec-5a75e
```

GitHub sayfasında görmeniz gerekenler:

| Öğe | Beklenen |
|---|---|
| README | `liteec-5a75e` başlığı + 4 badge görünür |
| Dosya sayısı | 79 |
| Klasörler | `docs/` `src/` `script/` `config/` `firmware/` `examples/` `.github/` |
| Actions | **CI** workflow'u otomatik çalışır (yeşil ✓ olmalı) |
| Lisans | Sağ kenarda "GPL-3.0 license" |

---

## Alternatif: SSH yerine Token (HTTPS)

SSH ile uğraşmak istemezseniz:

1. **https://github.com/settings/tokens** → **Generate new token (classic)**
2. **Note:** `liteec-5a75e-push`
3. **Expiration:** 30 gün (veya size uygun)
4. **Scopes:** ✅ `repo` (tüm alt kutuları)
5. **Generate token** → `ghp_xxxxxxxxxxxx` değerini kopyalayın (bir daha gösterilmez)
6. Terminalde:

```bash
cd /home/tevfik/Masaüstü/etherCatDosyalari
./script/push_github.sh --token ghp_xxxxxxxxxxxx
```

> Token komut satırına yazıldığı için kabuk geçmişine düşer. İş bitince
> `history -c` veya token'ı GitHub'dan **revoke** edin.

---

## Sorun giderme

| Hata | Neden | Çözüm |
|---|---|---|
| `Repository not found` | Depo GitHub'da yok | ADIM 1'i yapın |
| `Permission denied (publickey)` | SSH anahtarı eklenmemiş | ADIM 2'yi yapın |
| `could not read Username` | HTTPS + kimlik yok | Token kullanın (Alternatif bölüm) |
| `Updates were rejected` | Uzakta commit var (README eklenmiş) | `git pull --rebase origin main` sonra tekrar push |
| `Support for password authentication was removed` | GitHub parola kabul etmiyor | Token veya SSH kullanın |

### SSH bağlantısını test etmek

```bash
ssh -T git@github.com
```

Başarılıysa şunu yazar:

```
Hi Open-Change! You've successfully authenticated, but GitHub does not provide shell access.
```

---

## Özet — kopyala/yapıştır

```bash
# 1) GitHub'da bos depo olustur (tarayici):
#    https://github.com/new  ->  Owner: Open-Change  Name: liteec-5a75e
#    README / .gitignore / license SECMEYIN

# 2) SSH anahtarini ekle (tarayici):
#    https://github.com/settings/keys  ->  New SSH key
cat ~/.ssh/id_ed25519.pub

# 3) Baglantiyi test et:
ssh -T git@github.com

# 4) Yukle:
cd /home/tevfik/Masaüstü/etherCatDosyalari
git push -u origin main
```
