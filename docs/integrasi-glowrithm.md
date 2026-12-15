# Integrasi di web app Glowrithm

Cara web app Glowrithm memakai kontrol LED ini. Jalur berkas di bawah relatif terhadap repositori Glowrithm.

## Arsitektur

```mermaid
sequenceDiagram
    participant B as Browser (web app Glowrithm)
    participant S as Server Glowrithm (FastAPI, laptop yang sama)
    participant W as Windows (DirectShow, IKsControl)
    participant D as Dino-Lite Premier (chip Sonix)
    B->>D: getUserMedia: video 640 x 480 (Dino-Lite dipilih otomatis)
    B->>S: POST /api/v1/dinolite/led {"on": true}
    S->>W: KsProperty SET, unit ekstensi node 1, selector 1
    W->>D: 07 10 25 00, lalu 06 10 01 00
    S-->>B: {"led": true}
    Note over B,D: gambar langsung terang; tombol Lampu = POST on/off
    B->>S: keluar layar scan / ganti kamera / tutup halaman: {"on": false} (keepalive)
```

Video tetap dipegang browser. Server hanya mengirim perintah lampu. Ini bisa dilakukan karena perintah lewat
`IKsControl` diterima saat kamera sedang dipakai proses lain (lihat [cara-kerja.md](cara-kerja.md), bagian 6).

## Server: `backend/app/dinolite.py` dan `backend/app/main.py`

- `DinoLite` di `dinolite.py` memakai kode yang sama dengan `dinolite_led.py` di folder ini. Semua panggilan ke
  kamera dijalankan di **satu thread pekerja** (COM diinisialisasi sekali), dengan batas waktu 8 detik.
- Endpoint:

  | Endpoint | Isi |
  |---|---|
  | `GET /api/v1/dinolite` | `{"available", "connected", "name", "led", "detail"}` |
  | `POST /api/v1/dinolite/led` | body `{"on": true}` atau `{"on": false}`. Jawabannya sama dengan GET. `503` bila Dino-Lite tidak ada atau tidak merespons. |

- **Aturan akses** (perangkat keras di komputer server hanya boleh dikendalikan dari komputer itu):
  - alamat klien harus *loopback* (`127.0.0.1` / `::1`) **dan** header Host harus `localhost` / `127.0.0.1`. Ini
    menolak ponsel di jaringan yang sama, akses lewat alamat LAN, dan *DNS rebinding*;
  - untuk POST, header `Origin` (bila ada) harus sama dengan alamat server, sehingga situs lain ditolak;
  - API key (`X-API-Key`) tetap berlaku bila diatur;
  - bila ditolak: GET menjawab `available: false` dengan alasannya, POST menjawab `403`.
- Pengaturan: `GLOWRITHM_DINOLITE=1` (bawaan) atau `0` untuk mematikan fitur. Di luar Windows fitur ini otomatis mati.
- Baris perintah, dari `backend/`: `python -m app.dinolite status|on|off`.

## Web app: `web/app.js`, `web/camera.js`, `web/api.js`

- **Dino-Lite dipilih otomatis** di mode per-area. Kamera dikenali dari namanya: regex
  `/dino-?lite|\(a168:[0-9a-f]{4}\)/i`. Nama kamera baru terlihat setelah izin kamera diberikan. Karena itu, kalau
  Dino-Lite baru ketahuan setelah kamera pertama menyala, web app berpindah ke Dino-Lite. Kalau pengguna mengganti
  kamera sendiri, pilihannya dihormati. Dino-Lite yang dicabut dilupakan.
- **Resolusi:** untuk mikroskop diminta `width 1280, height 960, aspectRatio 4:3`. Dino-Lite Premier memberi 640 × 480,
  ukuran yang sama dengan foto latih.
- **Lampu:**
  - `POST on` dikirim **setelah** video berjalan;
  - tombol **Lampu** dipakai untuk mikroskop, menggantikan *torch* ponsel;
  - `POST off` dikirim saat keluar layar scan, ganti kamera, tab disembunyikan, atau halaman ditutup (`pagehide`,
    `fetch` dengan `keepalive`).
- **Foto = seluruh bingkai.** Untuk kamera biasa, foto dipotong sesuai area preview. Untuk Dino-Lite tidak ada
  pemotongan, dan preview memakai `object-fit: contain` supaya yang terlihat sama dengan fotonya.
- **Petunjuk cahaya:**
  - saat gambar gelap, LED mati: "Terlalu gelap: nyalakan lampu Dino-Lite";
  - saat gambar gelap, LED menyala: "tempelkan lensa ke kulit".

  Pemeriksa cahaya hanya melapor saat ada perubahan, jadi petunjuknya ditulis ulang setiap kali LED berubah.
- **Kalau tidak bisa:**
  - DinoCapture masih terbuka: layar meminta DinoCapture ditutup dan menampilkan tombol **Coba lagi**. Pengambilan foto
    dari folder DinoCapture tetap tersedia di bawahnya;
  - web app dibuka dari ponsel, alamat LAN, atau server lain: muncul satu pesan yang menjelaskan kenapa lampu tidak
    bisa dinyalakan.

## Pengujian di Glowrithm

| Uji | Isi | Hasil (15 Des 2026) |
|---|---|---|
| `backend/tests/test_dinolite.py` | aturan akses, origin, API key, error, tanpa perangkat (pengendali tiruan) | 9 lulus |
| `tests/web_e2e/dino_live.mjs` | Dino-Lite asli: dipilih otomatis, 640 × 480, LED nyala (register + kecerahan), tombol Lampu, petunjuk cahaya, foto seluruh bingkai, LED mati saat keluar dan saat ganti kamera | 14 cek lulus, beberapa kali jalan |
| `tests/web_e2e/e2e_webapp.mjs` | alur web lama dengan kamera palsu | 34/34 lulus |
| `tests/web_e2e/dino_folder.mjs` | ambil foto dari folder DinoCapture | lulus |

Perintah uji Dino-Lite asli (server Glowrithm berjalan di port 8000, DinoCapture tertutup):

```powershell
cd tests/web_e2e
$env:CHROME_PATH = "C:/Program Files/Google/Chrome/Application/chrome.exe"
node dino_live.mjs http://localhost:8000
```

Tanpa Dino-Lite, uji ini mencetak `SKIPPED` dan keluar dengan kode 0.
