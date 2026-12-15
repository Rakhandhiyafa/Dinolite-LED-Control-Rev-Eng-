# Cara kerja: menyalakan LED Dino-Lite tanpa SDK

Dokumen ini menjelaskan dari mana perintah LED berasal, bentuk byte-nya, dan cara Windows meneruskannya ke mikroskop.
Semua angka di sini dibaca langsung dari Dino-Lite Premier A168:0713 pada 15 Desember 2026, kecuali yang
disebut berasal dari sumber lain.

## 1. Kenapa browser tidak bisa

| Jalur di browser | Hasil |
|---|---|
| `getUserMedia` + constraint `torch` | `torch` umumnya hanya ada untuk lampu kilat kamera belakang ponsel. Track Dino-Lite tidak punya kemampuan `torch`. |
| WebUSB | Chrome memblokir perangkat kelas video (UVC) di WebUSB. |
| WebHID / Web Serial | Dino-Lite ini hanya punya interface video (lihat bagian 2), tanpa HID atau serial. |

Saat web app membuka Dino-Lite lewat `getUserMedia`, LED tetap mati. Itu juga yang dilaporkan pengguna saat mencoba.
Artinya perlu satu program lokal yang mengirim perintah LED. Web app tetap memegang video, sedangkan program lokal
hanya mengirim perintah lampu.

## 2. Isi Dino-Lite Premier (deskriptor USB)

Deskriptor ini dibaca hanya-baca dari cache deskriptor libusb0 (lihat riwayat). Dino-Lite Premier adalah kamera UVC
1.00 dengan dua interface:

```
interface 0  Video Control
  header
  input terminal        id 1   (sensor)
  processing unit       id 3   (brightness, contrast, ...)
  extension unit        id 4   GUID 28f03370-6311-4a2e-ba2c-6890eb334016  8 kontrol, bmControls 0x0f (selector 1-4)
  extension unit        id 5   GUID 2812ae3f-bcd7-4e11-a357-6f1edef7d61d  8 kontrol, bmControls 0xff
  output terminal       id 2
interface 1  Video Streaming (7 alternate setting)
```

**Unit ekstensi 4** adalah unit akses register chip kamera. GUID ini dikenal dipakai chip kamera **Sonix** untuk
membaca dan menulis register ASIC, misalnya di alat open-source Sonix UVC TestAP. Lembar data chipnya tidak kami
periksa. Yang kami periksa adalah perilakunya (bagian 3–5).

## 3. Protokol register (selector 1, 4 byte)

| Operasi | Permintaan | Data |
|---|---|---|
| **Tulis** register | `SET_CUR` | `[alamat & 0xFF, alamat >> 8, nilai, 0x00]` |
| **Baca** register | `SET_CUR`, lalu `GET_CUR` | kirim `[alamat & 0xFF, alamat >> 8, 0x00, 0xFF]`, lalu `GET_CUR` mengembalikan `[alamat & 0xFF, alamat >> 8, nilai, 0x00]` |
| Lihat isi unit | `GET_CUR` saja | register terakhir yang diakses siapa pun |

Hasil baca di perangkat:

| Register | Nilai | Arti |
|---|---|---|
| `0x101F` | `0x23` | chip ID |
| `0x1006` | `0x04` saat mati, `0x01` saat menyala | data GPIO: pin LED |
| `0x1007` | `0x25` | *enable*/arah GPIO |

Nama "data GPIO" dan "*enable* GPIO" adalah **dugaan** dari pola chip Sonix. Yang pasti adalah nilainya: urutan inilah
yang dikirim perangkat lunak Dino-Lite.

## 4. Urutan LED

Dari Dino-Lite Europe, untuk Dino-Lite Premier A168:0840, dikutip di mailing list linux-uvc-devel (2013):

```
nyala :  SET_CUR unit 4 selector 1  07 10 25 00    (register 0x1007 = 0x25)
         SET_CUR unit 4 selector 1  06 10 01 00    (register 0x1006 = 0x01)
mati  :  SET_CUR unit 4 selector 1  07 10 25 00
         SET_CUR unit 4 selector 1  06 10 04 00    (register 0x1006 = 0x04)
```

Petunjuk bahwa urutan yang sama berlaku untuk A168:0713:

1. Unit ekstensi 4 dan selector 1 ada, dengan panjang 4 byte.
2. Sebelum kami menulis apa pun, `GET_CUR` mengembalikan `07 10 25 00`. Itu persis tulisan pertama urutan di atas,
   kemungkinan sisa DinoCapture yang dipakai sebelumnya. Isi unit ini juga berubah karena aktivitas lain: setelah
   banyak sesi streaming terbaca `08 10 00 00`. Jadi ini petunjuk, bukan bukti.
3. Register `0x1006` = `0x04`, sama dengan nilai "mati" di urutan di atas. Register `0x1007` = `0x25`, sama dengan
   nilai yang ditulis urutan itu.
4. **Bukti:** kecerahan gambar naik dari sekitar 1 ke 16–41 saat `0x1006` ditulis `0x01`, dan turun lagi ke sekitar
   1 saat ditulis `0x04`.

## 5. Bentuk paket USB mentah

Sebagai referensi untuk platform lain:

```
SET_CUR  bmRequestType 0x21  bRequest 0x01  wValue 0x0100 (selector 1 << 8)  wIndex 0x0400 (unit 4 << 8 | interface 0)  wLength 4
GET_CUR  bmRequestType 0xA1  bRequest 0x81  wValue 0x0100                    wIndex 0x0400                              wLength 4
```

Di Windows paket ini **tidak** dikirim langsung. Driver kamera bawaan Windows (`usbvideo.sys`) memegang interface 0,
jadi perintahnya dikirim lewat driver itu (bagian 6).

## 6. Jalur Windows: DirectShow `IKsControl`

```
dinolite_led.py
  CoCreateInstance(CLSID_SystemDeviceEnum) -> ICreateDevEnum
  CreateClassEnumerator(CLSID_VideoInputDeviceCategory) -> IEnumMoniker
    IMoniker::BindToStorage -> IPropertyBag: FriendlyName, DevicePath (berisi "vid_a168&pid_0713")
    IMoniker::BindToObject  -> IBaseFilter (filter KS proxy kamera)
      QueryInterface IKsTopologyInfo: cari node bertipe KSNODETYPE_DEV_SPECIFIC (node 1 dan 2)
      QueryInterface IKsControl:
        KsProperty(KSP_NODE{ Set = GUID unit ekstensi, Id = selector 1,
                             Flags = KSPROPERTY_TYPE_SET|GET | KSPROPERTY_TYPE_TOPOLOGY,
                             NodeId = node yang menerima GUID itu }, data 4 byte)
```

Catatan penting:

- **Node ID tidak sama dengan unit ID.** Di topologi driver, unit ekstensi 4 berada di node **1**. Skrip mencoba
  setiap node `DEV_SPECIFIC`, dan node yang benar adalah yang menerima GUID unit tersebut.
- **Tetap berjalan saat kamera dipakai program lain.** Property dikirim lewat handle filter, bukan pin video. Saat
  Chrome streaming Dino-Lite, proses lain tetap bisa membuka filter dan mengirim `KsProperty`, dan ini sudah diuji.
- **Tanpa dependensi.** Semua panggilan COM dibuat lewat vtable dengan `ctypes.WINFUNCTYPE`: tidak perlu `comtypes`,
  `pywin32`, SDK, atau driver tambahan. Kode lengkapnya ada di `dinolite_led.py`, bagian *minimal COM through ctypes*.
- **Thread COM.** Panggil `CoInitializeEx` sekali per thread yang memakai kamera. Di server web, semua panggilan ke
  kamera dijalankan di satu thread pekerja (lihat [integrasi-glowrithm.md](integrasi-glowrithm.md)).

## 7. Kapan LED merespons

Dokumentasi SDK Dino-Lite menyebut LED "hanya bisa dikendalikan saat preview kamera sudah berjalan". Yang kami amati:

- Saat kamera streaming: perintah langsung terlihat, dalam 0,5 detik pengukuran.
- Saat tidak streaming: register tetap berubah, dan saat streaming dimulai lagi, gambarnya terang (36,4). Apakah
  lampu menyala fisik saat tidak streaming belum dilihat langsung.
- Karena itu web app dan demo mengirim `on` **setelah** video mulai, dan `off` saat berhenti.

## 8. Platform lain (belum diuji)

- **Linux:** driver `uvcvideo` menerima kueri kontrol unit ekstensi lewat ioctl `UVCIOC_CTRL_QUERY`. Alat seperti
  `uvcdynctrl` memakainya, misalnya `-S 4:1` ditambah data 4 byte di atas. Di thread 2013, ada pengguna yang perlu
  versi libwebcam terbaru. Repo `dinolite_uvc_led_control` memakai unit 4 dengan **selector dan data yang berbeda**
  untuk model A168:0980 dan A168:0890, jadi selalu periksa modelnya.
- **macOS:** butuh akses USB tingkat rendah ke interface yang dipegang driver kamera. Tidak dicoba.
