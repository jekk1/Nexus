# Nexus Desktop Music Player

> **WARNING / DISCLAIMER:**
> Versi ini masih dalam tahap pengembangan aktif (**UNSTABLE / BETA**). Beberapa fitur mungkin mengalami perubahan atau membutuhkan penyesuaian pada perangkat tertentu.

Nexus adalah aplikasi pemutar musik desktop modern berbasis Python dan CustomTkinter dengan fitur pemutaran musik lokal, lirik otomatis, terjemahan lirik Bahasa Indonesia, pemutaran video latar belakang, visualizer, equalizer, dan efek DSP audio.

---

## Cara Mendapatkan YouTube Data API v3 Key

Fitur pencarian video dan streaming latar belakang di Nexus membutuhkan **YouTube Data API v3 Key**. Berikut panduan langkah-langkah untuk mendapatkan API Key secara gratis dari Google Cloud Console:

1. Buka [Google Cloud Console](https://console.cloud.google.com/).
2. Buat proyek baru (*Create Project*) atau pilih proyek yang sudah ada.
3. Masuk ke menu **APIs & Services** > **Library**.
4. Cari **YouTube Data API v3** pada kolom pencarian, lalu klik **Enable**.
5. Setelah API diaktifkan, masuk ke menu **APIs & Services** > **Credentials**.
6. Klik tombol **Create Credentials** di bagian atas, lalu pilih **API key**.
7. Salin (*copy*) API Key yang berhasil dibuat.
8. Buka aplikasi Nexus, masuk ke bagian menu Settings / YouTube API, lalu masukkan (*paste*) API Key kamu.

---

## Cara Menggunakan

### Running dari Source Code
```bash
pip install -r requirements.txt
python main.py
```

### Build ke Executable (.exe)
Jalankan skrip otomatis:
```cmd
build_app.bat
```
Hasil executable (`Nexus.exe`) akan otomatis berada di folder `dist/`.
