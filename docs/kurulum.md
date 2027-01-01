# Kurulum

## 1. Gereksinimler

| Bileşen | Sürüm / Not |
|---|---|
| LinuxCNC | 2.9+ (POSIX realtime) |
| IgH EtherCAT Master | `ec_master` + `ec_r8169` çekirdek modülleri |
| OSS CAD Suite | `yosys`, `nextpnr-ecp5`, `openFPGALoader` |
| LiteX / Migen | `litex` + `migen` (venv içinde) |
| Python | 3.10+ |
| DirtyJTAG | USB JTAG programlayıcı (`1209:c0ca`) |

## 2. Araç zinciri

### Tek komut (önerilen)

```bash
./script/install.sh
```

Sırayla: sistem paketleri → LiteX + OSS CAD Suite → IgH EtherCAT master →
udev kuralları → `liteec` HAL bileşeni → ortam kontrolü.

| Komut | Ne yapar |
|---|---|
| `./script/install.sh` | Tam kurulum |
| `./script/install.sh --check` | Sadece ortam kontrolü |
| `./script/install.sh --driver` | Sadece `liteec` bileşenini derle |

### Adım adım (elle)

```bash
./script/install_deps.sh            # sistem paketleri
./script/install_litex_toolchain.sh # OSS CAD Suite + LiteX
./script/install_ethercat_master.sh # IgH EtherCAT master
./script/install_udev.sh            # USB/JTAG udev kuralları
```

Kurulum sonrası ortam kontrolü:

```bash
./script/check_env.sh
```

## 3. Sürücü (`liteec` HAL bileşeni)

```bash
./script/build_liteec_ecrt.sh       # src/liteec.comp -> liteec.so
```

Çıktı: `src/liteec.so` (LinuxCNC `loadrt liteec` ile yüklenir).

## 4. EtherCAT master

```bash
sudo /usr/sbin/ethercatctl start
sleep 12
ethercat slaves
```

> **Parola gerekmesin (önerilen):** script'ler `sudo -n` kullanır. Bir kez
> NOPASSWD kuralı ekleyin:
>
> ```bash
> echo "$USER ALL=(ALL) NOPASSWD: /usr/sbin/ethercatctl, /usr/bin/ethercat" \
>   | sudo tee /etc/sudoers.d/ethercat
> sudo chmod 0440 /etc/sudoers.d/ethercat
> ```
>
> **Not:** Hiçbir script'te sudo parolası **gömülü değildir**. Gerekirse
> `SUDO_PW=... ./script/restart_linuxcnc.sh` ile ortam değişkeni verilebilir.

Beklenen çıktı:

```
0  0:0  PREOP  +  0xdeadbabe:0x00000001
```

> **NOT:** Master başlatıldıktan sonra ~12 s beklenir; tarama bu sürede
> tamamlanır. Bu bekleme olmadan `Waited 3 seconds for master` hatası alınır.

## 5. LinuxCNC yapılandırması

| Dosya | Görev |
|---|---|
| `config/ethercat.ini` | LinuxCNC ini (4 eksen: X Y Z A) |
| `config/ethercat.hal` | HAL bağlantıları (`loadrt liteec`, eksen zinciri) |
| `config/ethercat-slave.xml` | ESI (slave tanımı) |
| `config/pin.json` | FPGA pin atamaları |

## 6. İlk çalıştırma sırası

```bash
# 1) Bitstream yükle (SRAM)
openFPGALoader -c dirtyJtag --freq 500000 build/<bitstream>.bit

# 2) Master + LinuxCNC (OP + makine ON otomatik)
./script/restart_linuxcnc.sh

# 3) Doğrula
halcmd -s getp liteec.op-state        # 27
halcmd -s getp liteec.connected       # TRUE
halcmd -s getp liteec.wkc             # 1
halcmd -s getp halui.machine.is-on    # TRUE
```

## 7. Sık karşılaşılan sorunlar

| Belirti | Neden | Çözüm |
|---|---|---|
| `ethercat slaves` boş, `Rx frames: 0` | FPGA'da bitstream yok (SRAM silinmiş) | Bitstream'i yeniden yükle |
| `fails to open device / JTAG init failed` | DirtyJTAG frekansı çok yüksek | `--freq 500000` kullan |
| `HAL: ERROR: duplicate component name` | Eski LinuxCNC/HAL kalıntısı | `halcmd stop` → `unload all` → `realtime stop` |
| `machine.is-on=FALSE` | E-stop zinciri | `./script/restart_linuxcnc.sh` (otomatik reset) |
| `Waited 3 seconds for master` | Master henüz hazır değil | 12 s bekle veya master'ı yeniden başlat |
| GUI'de "Restart it? Yes/No" | `/tmp/linuxcnc.lock` bayat | `rm -f /tmp/linuxcnc.lock` |

Ayrıntılı sorun giderme: `docs/SORUN_GIDERME.md` (ana proje dizini).
