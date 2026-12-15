# Riwayat percobaan (15 Desember 2026)

Urutan apa saja yang dicoba sampai LED Dino-Lite bisa dinyalakan dari web app, termasuk jalan buntunya. Perangkat:
Dino-Lite Premier, USB A168:0713. Di badan alat hanya tertulis "Dino-Lite, Digital Microscope, Premier", tanpa nomor
model. Laptop memakai Windows 11 dan Chrome.

## 0. Titik awal

- Foto diambil di DinoCapture dengan LED menyala. Web app Glowrithm mengambil foto terbaru dari folder simpan
  DinoCapture (`Documents\Digital Microscope`) secara otomatis.
- Permintaan berikutnya: preview dan ambil foto langsung di web app, dengan lampu Dino-Lite menyala.

## 1. Dino-Lite sebagai kamera biasa di browser: gambar ada, lampu mati

- Dino-Lite dikenali Chrome sebagai `Dino-Lite Premier (a168:0713)`, maksimal **640 × 480**. Ukurannya sama dengan
  foto latih model.
- Selama DinoCapture terbuka, browser tidak bisa membuka kamera (`NotReadableError`), karena hanya satu program yang
  boleh memakainya.
- Setelah DinoCapture ditutup, video muncul, tetapi **LED tetap mati**. Gambarnya gelap, kecerahan sekitar 1.

## 2. Jalur resmi: SDK dan alat LED Dino-Lite (tidak tersedia)

- **Dino-Lite SDK 64-bit (DNX64.dll)** dengan modul Python `DNX64` (`SetLEDState(index, 1)`). SDK ini tidak bisa
  diunduh bebas dan harus diminta ke Dino-Lite atau distributor.
- **Alat LED dari support Dino-Lite**, yaitu `DN_DS_Ctrl.exe LED on -CAM0` dari paket "Dino-Lite DOS Control". Alat
  ini juga harus diminta ke support.
- Keduanya tidak ada di laptop. Jalur ini dicatat sebagai cadangan.

## 3. Petunjuk di laptop: filter driver libusb0 dari Dino-Lite

- Ada folder `C:\Program Files\Dino-Lite` berisi paket driver: `libusb0.dll`, `install-filter.exe`, dan lisensi
  libusb.
- Filter libusb0 aktif pada perangkat. pyusb dengan backend libusb0 menemukan `a168:0713`, dan deskriptornya bisa
  dibaca dari cache. Dari sinilah ditemukan **unit ekstensi id 4**, GUID `28f03370-...`.

## 4. Jalan buntu: transfer kontrol lewat libusb0

- `ctrl_transfer` di pyusb gagal dengan `could not claim interface 0, invalid configuration 0`. Interface 0 dipegang
  driver kamera Windows.
- Memanggil backend libusb0 langsung tanpa *claim* membuat panggilannya **macet di kernel**, padahal timeout-nya
  1,5 detik. `Stop-Process -Force` tidak bisa langsung menghentikan prosesnya. Proses itu baru keluar setelah
  beberapa detik, dan kamera tetap normal setelahnya.
- **Pelajaran:** jangan pakai libusb/pyusb pada Dino-Lite yang sedang dipakai driver kamera Windows.

## 5. Kunci: urutan LED dari Dino-Lite Europe

- Thread linux-uvc-devel 2013, *switching light on device Dino-Lite Premier*, membahas model A168:0840. Di thread itu,
  seorang pengguna membagikan urutan yang ia dapat dari Dino-Lite Europe: dua perintah `SET_CUR` ke **unit 4 selector 1**:
  `07 10 25 00`, lalu `06 10 01 00` untuk nyala atau `06 10 04 00` untuk mati.
- Repo Linux `dinolite_uvc_led_control` memakai perintah lain untuk A168:0980 dan A168:0890. Jadi perintahnya memang
  bisa berbeda antar-model.

## 6. Jalur Windows yang benar: DirectShow `IKsControl` (hanya baca dulu)

- Dino-Lite dibuka lewat DirectShow. Topologinya punya dua node `DEV_SPECIFIC` (1 dan 2), dan node 1 menerima GUID
  unit ekstensi 4.
- `GET_CUR` saja, tanpa menulis apa pun, mengembalikan `07 10 25 00`. Itu persis tulisan pertama urutan Dino-Lite.
- Baca register dengan protokol Sonix: chip ID `0x101F` = `0x23`, `0x1006` = `0x04` (nilai "mati"), dan `0x1007` =
  `0x25`.
- Semua cocok dengan urutan untuk Premier 0840, jadi aman untuk mencoba menulis dua register itu saja.

## 7. Bukti: kecerahan gambar

| Percobaan | LED mati | LED menyala | Mati lagi |
|---|---|---|---|
| Satu proses: OpenCV (DirectShow) streaming, lalu tulis register | 0,9 | 37,8 dan 39,4 | 3,3 dan 0,9 |
| **Chrome** streaming, register ditulis dari **proses Python lain** | 0,9 | 41,0 dan 38,8 | 1,0 |
| LED dinyalakan saat tidak ada streaming, lalu Chrome membuka kamera lagi | – | 36,4 | 1,0 |

Hasil baris kedua menentukan arsitektur: web app memegang video, dan server lokal cukup mengirim perintah lampu.

## 8. Integrasi dan pengujian

- Modul `backend/app/dinolite.py` di Glowrithm memakai kode yang sama dengan `dinolite_led.py`. Endpoint-nya:
  `GET /api/v1/dinolite` dan `POST /api/v1/dinolite/led`. Detail lengkap ada di
  [integrasi-glowrithm.md](integrasi-glowrithm.md).
- Uji di Glowrithm:
  - 9 uji API (aturan akses, tanpa perangkat);
  - 14 cek uji end-to-end dengan Dino-Lite asli (`tests/web_e2e/dino_live.mjs`), lulus pada beberapa kali jalan;
  - uji web lama dengan kamera palsu tetap 34/34 lulus.
- Dua kesalahan di uji, bukan di aplikasi, ditemukan dan diperbaiki:
  - fungsi tunggu yang membaca tombol sebelum layar siap;
  - ambang kecerahan "menyala" yang terlalu tinggi (15). Angka menyala bisa serendah 16 tergantung yang disorot,
    jadi ambangnya diganti 8. Saat mati selalu sekitar 1.
- Satu bug aplikasi ditemukan lewat uji: petunjuk "terlalu gelap" tidak ikut berubah saat LED berubah. Sudah
  diperbaiki.

## Yang belum diketahui

- Apakah status LED bertahan setelah Dino-Lite dicabut dan dicolok lagi.
- Apakah lampu menyala fisik saat tidak ada program yang streaming.
- Apakah model Dino-Lite lain, seperti Edge atau seri AM4xxx/AM7xxx, memakai register dan nilai yang sama.
