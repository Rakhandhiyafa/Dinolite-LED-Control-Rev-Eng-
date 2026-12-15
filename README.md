# Dino-Lite LED Control (Windows, tanpa SDK)

Nyalakan dan matikan LED mikroskop USB **Dino-Lite Premier** dari Python di Windows, **tanpa DinoCapture dan tanpa
Dino-Lite SDK**. Ini juga berjalan **saat kameranya sedang dipakai program lain** (browser, OpenCV, OBS). Folder ini
dibuat untuk aplikasi web Glowrithm (proyek capstone), supaya foto kulit bisa diambil langsung dari web app dengan
lampu Dino-Lite menyala.

> **English summary.** Switch the LEDs of a Dino-Lite Premier USB microscope from Python on Windows, without
> DinoCapture or the Dino-Lite SDK, even while a browser streams the camera. The script writes two registers of
> the microscope's camera chip, the same ones Dino-Lite's own software writes. It writes them through that chip's
> UVC extension unit, reached with DirectShow `IKsControl` in plain `ctypes` (standard library only). Tested on a
> Dino-Lite Premier, USB `A168:0713`, Windows 11.

![Demo: Dino-Lite langsung di Chrome dengan lampu menyala](docs/img/demo.jpg)

## Hasil uji (Dino-Lite Premier A168:0713, Windows 11, 15 Desember 2026)

Kecerahan rata-rata gambar (skala 0–255). Mikroskop diarahkan ke meja.

| Uji | LED mati | LED menyala | Mati lagi |
|---|---|---|---|
| Satu proses: OpenCV streaming + perintah LED | 0,9 | 37,8 – 39,4 | 0,9 – 3,3 |
| Chrome streaming, perintah LED dari proses lain | 0,9 | 38,8 – 41,0 | 1,0 |
| `tools/brightness_check.py` | 0,9 | 19,7 | 1,8 |
| `demo/` di Chrome (`tests/demo_check.mjs`) | 1 | 19 | – |

Angka saat menyala berubah-ubah menurut benda yang disorot dan *auto-exposure* kamera. Saat mati, angkanya selalu
sekitar 1. Jika LED dinyalakan saat kamera tidak dipakai, kamera tetap terang saat streaming dimulai lagi (36,4).

## Isi folder

```
dinolite_led.py          skrip utama: info, status, on, off, read (Python standar, tanpa pip)
tools/
  brightness_check.py    bukti: ukur kecerahan gambar saat LED mati/nyala (butuh opencv-python, numpy)
  requirements.txt
demo/
  server.py              server lokal kecil (Python standar) dengan /api/status dan /api/led
  index.html             Dino-Lite langsung di browser + tombol Lampu + Ambil foto
tests/
  demo_check.mjs         uji otomatis demo di Chrome dengan Dino-Lite asli (puppeteer-core)
docs/
  cara-kerja.md          protokolnya: chip Sonix, unit ekstensi UVC, register LED, IKsControl
  riwayat-percobaan.md   apa saja yang dicoba (termasuk yang gagal) dan hasilnya
  integrasi-glowrithm.md bagaimana web app Glowrithm memakainya
```

## Mulai cepat

Syarat: Windows 10/11, Python 3.8+ **64-bit**, dan Dino-Lite tercolok. Tidak perlu instal apa pun.

### 1. Skrip LED

```powershell
python dinolite_led.py info
python dinolite_led.py on
python dinolite_led.py status
python dinolite_led.py off
python dinolite_led.py read 0x101f
```

Contoh keluaran `info`:

```
Video cameras (DirectShow / OpenCV CAP_DSHOW index):
  [0] Integrated Camera  (USB 5986:212b)
  [1] Dino-Lite Premier  (USB a168:0713)  <- Dino-Lite

Dino-Lite Premier: register unit at KS node 1 (vendor nodes [1, 2])
  chip ID     0x101F = 0x23
  GPIO data   0x1006 = 0x04  (LEDs off)
  GPIO enable 0x1007 = 0x25  (Dino-Lite writes 0x25)
```

Lampu terlihat menyala saat kamera sedang dipakai, misalnya di browser, OBS, Kamera Windows, atau
`tools/brightness_check.py`. Kalau lebih dari satu Dino-Lite tercolok, tambahkan `--index 1`, dan seterusnya.

### 2. Bukti lewat kecerahan gambar

```powershell
pip install -r tools/requirements.txt
python tools/brightness_check.py
```

Skrip ini membuka Dino-Lite lewat OpenCV dan mengukur kecerahan saat LED mati, menyala, lalu mati lagi. Setelah
itu kondisi LED dikembalikan seperti semula. Tidak ada gambar yang disimpan. DinoCapture harus ditutup dulu.

### 3. Demo di browser

```powershell
python demo/server.py
```

Buka `http://localhost:8765/` di Chrome atau Edge, lalu izinkan kamera. Halaman ini melakukan hal berikut:

- memilih Dino-Lite sendiri;
- menampilkan seluruh bingkai 4:3 (640 × 480);
- meminta server menyalakan lampu;
- tombol **Lampu** mematikan dan menyalakan lampu;
- tombol **Ambil foto** mengunduh seluruh bingkai sebagai JPEG;
- lampu mati saat halaman ditutup atau server dihentikan.

### 4. Uji otomatis demo

Jalankan saat `demo/server.py` hidup, Dino-Lite tercolok, dan DinoCapture tertutup:

```powershell
cd tests
npm install
node demo_check.mjs
```

## Cara kerjanya, singkat

1. Dino-Lite Premier adalah webcam UVC biasa yang memakai **chip kamera Sonix** (chip ID `0x23`). LED-nya
   terhubung ke **pin GPIO** chip itu.
2. Chip tersebut punya **unit ekstensi UVC** untuk membaca dan menulis register. GUID-nya
   `28f03370-6311-4a2e-ba2c-6890eb334016`, unit ID 4, selector 1, data 4 byte:
   `[alamat rendah, alamat tinggi, nilai, 0x00 = tulis / 0xFF = baca]`.
3. Urutan LED milik Dino-Lite sendiri:
   - register `0x1007` = `0x25`;
   - lalu register `0x1006` = `0x01` untuk **nyala**, atau `0x04` untuk **mati**.
4. Windows membuka unit ekstensi kamera UVC mana pun lewat **DirectShow `IKsControl::KsProperty`**. Perintah ini
   melewati driver kamera, bukan jalur video, jadi tetap bisa dikirim saat browser sedang streaming.
5. Browser sendiri tidak bisa melakukannya. `torch` hanya ada untuk kamera ponsel, dan WebUSB memblokir perangkat
   kelas video. Karena itu, web app meminta server lokal di laptop yang sama.

Penjelasan lengkap, termasuk bentuk paket USB mentahnya, ada di [docs/cara-kerja.md](docs/cara-kerja.md).

## Dipakai dari kode Python

```python
from dinolite_led import DinoLite

with DinoLite() as scope:          # Dino-Lite pertama yang tercolok
    print(scope.camera.name)       # "Dino-Lite Premier"
    scope.set_led(True)            # nyala; mengembalikan status register setelahnya
    print(scope.led())             # True
    print(hex(scope.unit.read(0x101F)))   # chip ID, hanya baca
```

`scope.camera.index` adalah indeks yang sama dengan `cv2.VideoCapture(index, cv2.CAP_DSHOW)`.

## Batasan dan keamanan

- **Yang sudah diuji baru satu model**, yaitu Dino-Lite Premier A168:0713. Di mailing list Linux, Dino-Lite Europe
  memberi urutan yang sama untuk Premier A168:0840. Model lain mungkin memakai chip atau pin yang berbeda. Jalankan
  `info` dulu: kalau unit register tidak ditemukan, skrip berhenti tanpa menulis apa pun. LED model AM211, AM2011, dan
  AM2111 memang selalu menyala.
- **Hanya dua register LED yang ditulis**, dengan nilai yang sama seperti yang ditulis perangkat lunak Dino-Lite.
  Sengaja **tidak ada** perintah tulis register bebas. Register lain mengatur sensor dan clock, dan salah tulis bisa
  membuat kamera macet sampai dicabut.
- **Jangan pakai libusb/pyusb** pada Dino-Lite ini. Paket driver Dino-Lite memasang filter libusb0. Saat dicoba,
  panggilan transfer kontrolnya macet di kernel dan prosesnya tidak bisa dihentikan sampai panggilan itu selesai.
  Lihat [docs/riwayat-percobaan.md](docs/riwayat-percobaan.md).
- **Satu program per kamera.** Saat DinoCapture terbuka, browser dan OpenCV tidak bisa membuka Dino-Lite.
  Perintah LED sendiri tetap terkirim.
- **Belum diuji:** apakah status LED tetap tersimpan setelah Dino-Lite dicabut lalu dicolok lagi, dan apakah lampu
  menyala fisik saat tidak ada program yang streaming. Setelah dicolok ulang, kirim saja `on` lagi.
- **Server demo hanya untuk komputer itu sendiri.** Server hanya mendengarkan di `127.0.0.1`, hanya menerima Host
  `localhost`, dan menolak POST dari situs lain.

## Referensi

- Dino-Lite US, *How do I control my Dino-Lite LEDs without DinoCapture?*:
  https://www.dinolite.us/support/control-dino-lite-leds/
- Dino-Lite US, *Control Dino-Lite with Python* (butuh SDK 64-bit, diminta ke distributor):
  https://www.dinolite.us/support/control-dino-lite-python/
- Dino-Lite, DNX64 Python API (`SetLEDState`): https://github.com/dino-lite/DNX64-Python-API
- linux-uvc-devel, thread *switching light on device Dino-Lite Premier* (2013). Thread ini memuat urutan register LED
  dari Dino-Lite Europe untuk A168:0840:
  https://sourceforge.net/p/linux-uvc/mailman/linux-uvc-devel/thread/51F53C45.5080705@gmail.com/
- miked63017, *dinolite_uvc_led_control* (Linux, model A168:0980 dan A168:0890, perintah berbeda):
  https://github.com/miked63017/dinolite_uvc_led_control
- MATLAB Answers, LED Dino-Lite lewat `DN_DS_Ctrl.exe` (alat dari support Dino-Lite):
  https://www.mathworks.com/matlabcentral/answers/470760-turning-off-dinolite-edge-led

## Lisensi

Belum ditentukan. Pilih lisensi, misalnya MIT, sebelum repositori ini dibuat publik. "Dino-Lite" dan "DinoCapture"
adalah merek milik AnMo Electronics. Proyek ini tidak berafiliasi dengan mereka.
