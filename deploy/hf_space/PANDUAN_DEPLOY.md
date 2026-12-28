# Deploy aplikasi ke Hugging Face Space

Susunan akhirnya:

```
Pengguna → https://<user>-manga-translator.hf.space
             └─ Space (Docker, GPU T4)
                  ├─ Next.js (port 7860, publik)
                  └─ Flask + pipeline (127.0.0.1:5000, hanya lewat proxy /backend)
                        ├─ model  ← repo model PRIVATE di Hugging Face (diunduh saat start)
                        ├─ Qwen3.5-9B ← Inference Endpoint yang sudah ada (pakai token)
                        └─ PostgreSQL ← Neon (gratis, di luar Space)
```

Terjemahan berjalan sebagai *job* di latar belakang. Frontend mengirim berkas, lalu menanyakan status
setiap 3 detik sampai PDF siap. Cara ini tidak bergantung pada batas waktu proxy Space.

## Yang perlu disiapkan

- **Akun Hugging Face PRO** ($9/bulan). Docker Space untuk akun pribadi membutuhkan PRO.
- **Billing aktif** di Hugging Face, untuk GPU Space dan endpoint.
- **Akun Neon** (https://neon.tech) untuk database. Paket gratis cukup untuk demo.
- **Token Hugging Face (fine-grained)**, dibuat di Settings → Access Tokens, dengan izin:
  - *write* ke repo akunmu (untuk upload model dan push Space dari laptop);
  - *read* ke repo model private dan *Make calls to Inference Endpoints* (untuk Space).

  Satu token boleh dipakai untuk keduanya, atau buat dua token terpisah (lebih aman: token Space
  hanya *read* + *inference*).

## Langkah 1: Database (Neon)

1. Buat project baru di Neon, pilih region **Singapore** (paling dekat dengan Indonesia).
2. Salin *connection string*. Bentuknya:
   `postgresql://neondb_owner:xxxx@ep-xxxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require`
3. Simpan untuk `DATABASE_URL` di Langkah 5. Tabel dibuat otomatis saat backend pertama kali jalan.

Catatan: PDF yang ditambahkan ke perpustakaan disimpan di database. Paket gratis Neon ±0,5 GB, jadi
cukup untuk demo tetapi bukan untuk banyak pengguna.

## Langkah 2: Endpoint Qwen 9B

1. Buka endpoint di https://endpoints.huggingface.co.
2. Ubah **Security level** dari *Public* menjadi **Protected**. Setelah itu hanya permintaan dengan
   token yang dilayani; sebelumnya siapa pun yang tahu URL-nya bisa memakai (dan kamu yang bayar).
3. Aktifkan **scale-to-zero**, misalnya setelah 15 menit tidak dipakai. Backend menunggu endpoint
   menyala sampai 15 menit (`LLM_API_COLD_START_WAIT=900`), jadi terjemahan pertama setelah endpoint
   tidur akan lama, tetapi tidak gagal.

## Langkah 3: Upload model ke repo private (sekali)

Dari folder proyek (`Multi-Stage-Deep-Learning-Pipeline-for-Automated-Manga-Translation`), di PowerShell:

```
backend\env\Scripts\activate
hf auth login
python deploy\hf_space\upload_models.py --repo <user>/manga-app-models
```

Skrip ini membuat repo **private** dan mengunggah ±1 GB model: YOLO, OCR, GATv2, identitas, tagger,
LaMa, dan segmentasi balon. Model lama (`*_old.onnx`) dan adapter Qwen 2B tidak ikut. Repo ini harus
tetap private karena modelnya dilatih dengan Manga109.

`tagger_fp16_new.safetensors` diunggah dengan nama `tagger_fp16.safetensors`, yaitu nama yang dicari
backend. Jangan mengatur `TAGGER_MODEL_PATH` di Space.

Jalankan lagi skrip ini setiap kali ada model yang berubah, lalu *Restart* Space, karena model diunduh
saat Space menyala.

## Langkah 4: Buat Space dan kirim kode

```
python deploy\hf_space\push_space.py --space <user>/manga-translator --create
```

Skrip ini membuat Space (Docker, private) lalu mengirim `Dockerfile`, `start.sh`, kode backend, dan
kode frontend. File `.env`, `.env.local`, model, venv, dan `node_modules` tidak pernah ikut. Untuk
memeriksa isinya tanpa mengirim apa pun:

```
python deploy\hf_space\push_space.py --space <user>/manga-translator --dry-run C:\temp\space_preview
```

Jalankan perintah push yang sama lagi setiap kali kode berubah; Space akan membangun ulang otomatis.

## Langkah 5: Pengaturan Space

Buka `https://huggingface.co/spaces/<user>/manga-translator` → **Settings**.

1. **Space hardware**: mulai dengan **Nvidia T4 – small** ($0,40/jam: 4 vCPU, 15 GB RAM, 16 GB VRAM).
   Pipeline tanpa LLM hanya butuh ±4 GB VRAM. OCR berjalan di CPU, jadi dengan 4 vCPU satu halaman
   kira-kira ±13–15 detik. Kalau terasa lambat, ganti ke **T4 – medium** ($0,60/jam, 8 vCPU) di
   Settings; kodenya tidak perlu diubah.
2. **Sleep time**: misalnya **1 jam**. Space yang tidur tidak ditagih dan bangun lagi saat dibuka.
3. **Variables and secrets** (tombol *New variable* dan *New secret*):

   | Jenis | Nama | Isi |
   |---|---|---|
   | Variable | `MODELS_REPO` | `<user>/manga-app-models` |
   | Variable | `LLM_API_BASE_URL` | URL endpoint + `/v1`, misalnya `https://6b014f2ff37d8c631304ac6d.endpoints.huggingface.cloud/v1` |
   | Variable | `LLM_API_MODEL` | `nando123G/qwen35-9b-manga-merged` |
   | Secret | `HF_TOKEN` | token dengan *read* ke repo model |
   | Secret | `LLM_API_KEY` | token dengan izin *Inference Endpoints* (boleh sama dengan `HF_TOKEN`) |
   | Secret | `DATABASE_URL` | connection string Neon dari Langkah 1 |
   | Secret | `SECRET_KEY` | string acak baru |
   | Secret | `JWT_SECRET_KEY` | string acak baru (beda dari `SECRET_KEY`) |

   Buat string acak dengan:
   `python -c "import secrets; print(secrets.token_hex(32))"`

   **Jangan memakai nilai dari `backend/.env`**, karena file itu ada di git. Pengaturan lain (hash
   password, batas token LLM, dan parameter decoding) sudah diisi di `Dockerfile`.
4. **Visibility**: selama uji coba biarkan **private** (hanya kamu yang bisa membuka). Untuk
   responden, ubah ke **Protected**: aplikasinya bisa dibuka semua orang, tetapi kodenya tetap
   tertutup (fitur PRO).
5. Klik **Factory rebuild** setelah semua pengaturan terisi.

## Langkah 6: Build dan start pertama

Pantau tab **Logs**.

- **Build**: ±15–30 menit pertama kali (PyTorch dan dependensi). Build berikutnya lebih cepat
  karena memakai cache.
- **Start**: urutan baris yang normal:
  1. `[start] downloading models from <user>/manga-app-models`
  2. `[models] balloon_seg, best.pt, ...`
  3. `[start] GPU: Tesla T4`
  4. baris gunicorn `Listening at: http://127.0.0.1:5000`
  5. baris Next.js `Ready`

  Status Space berubah menjadi **Running**.

## Langkah 7: Uji

1. Buka `https://<user>-manga-translator.hf.space`.
2. Daftar akun, lalu login.
3. Unggah satu halaman OpenMantra (bukan Manga109) dan terjemahkan.
   - Terjemahan pertama lebih lama: model dimuat ±1 menit, ditambah waktu menyalakan endpoint 9B
     kalau sedang tidur.
   - Berikutnya ±15–20 detik per halaman.
4. Tambahkan hasilnya ke perpustakaan, lalu buka di pembaca.

### Mengukur waktu per tahap

Setiap terjemahan mencatat berapa detik tiap tahap pipeline berjalan di Space:

- **Browser**: tekan F12 → tab *Network* sebelum mengunggah, lalu buka permintaan `result`. Header
  respons `X-Stage-Timings` berisi detik tiap tahap (detection, reading_order, ocr, typography, speaker,
  identity, tagger, translation, inpainting, balloon_segmentation, typesetting, total).
- **Tab Logs Space**: cari baris `<tahap> finished in ... s.` dan `Pipeline finished in ... s.`

`total` dihitung dari awal deteksi YOLO sampai PDF selesai disusun, tanpa waktu antre dan unggah.
Terjemahan pertama setelah Space menyala ikut menghitung waktu memuat model, dan `translation`
ikut menghitung waktu menunggu endpoint 9B bangun, jadi untuk angka skripsi pakai run kedua dan
seterusnya, sebaiknya rata-rata beberapa halaman.

## Operasional

- **Setelah dipakai**: *Pause* Space (Settings → Pause) dan *Pause* endpoint, atau andalkan sleep
  time dan scale-to-zero. Ruang yang di-pause atau tidur tidak ditagih.
- **Biaya per jam saat aktif**: Space T4 small $0,40 (medium $0,60) + endpoint L4 ±$0,80. Ditambah PRO $9/bulan;
  Neon gratis.
- **Sebelum demo atau kuesioner**: buka situsnya dan jalankan satu terjemahan ±10 menit sebelumnya,
  supaya Space dan endpoint sudah menyala.
- **Antrean**: GPU hanya satu, jadi terjemahan diproses satu per satu. Paling banyak 5 job aktif (satu
  berjalan, empat menunggu); selebihnya mendapat pesan bahwa penerjemah sedang sibuk. Hasil disimpan 1 jam
  di memori, jadi hilang kalau Space restart.

## Masalah yang mungkin muncul

| Gejala | Penyebab dan solusi |
|---|---|
| Build gagal di `npm run build` dengan pesan font Google / module not found | Unduhan font dari Google sempat gagal. Klik **Rebuild**. |
| Log: `Set the Space variable MODELS_REPO` | Variabel `MODELS_REPO` belum diisi. |
| Log: 401/403 saat mengunduh model | `HF_TOKEN` tidak punya akses *read* ke repo model. |
| Space restart terus, log menyebut koneksi database | `DATABASE_URL` salah atau tanpa `?sslmode=require`. |
| `[start] GPU: none (CPU only)` | Hardware Space masih CPU. Pilih T4 di Settings. |
| Terjemahan gagal: `LLM API returned HTTP 401` | `LLM_API_KEY` salah atau token tidak punya izin Inference Endpoints. |
| Terjemahan sangat lama lalu gagal dengan HTTP 503 | Endpoint belum menyala dalam 15 menit. Nyalakan endpoint manual di dashboard. |
| Halaman ditampilkan dengan sebagian teks masih Jepang | Satu halaman gagal diterjemahkan LLM (lihat log `Page N was not translated`). |

## Yang diubah di kode untuk deploy ini

- `backend/app/config.py`: menerima `DATABASE_URL` (Neon/Supabase); mode lokal `POSTGRES_*` tetap jalan.
- `backend/app/routes/translate_jobs.py`: endpoint job `POST /kai/manga/translate/jobs`,
  `GET /kai/manga/translate/jobs/<id>`, dan `GET /kai/manga/translate/jobs/<id>/result`. Endpoint
  `/translate` tetap ada untuk dipakai langsung.
- `frontend/src/lib/api.ts` (`translateManga`): tombol terjemahkan memakai alur job.
- `backend/app/ml/context_aware_translator.py`: `LLM_API_COLD_START_WAIT` untuk menunggu endpoint yang
  sedang menyala.
- `frontend/package.json`: Next.js 16.4.3 → 16.4.6 (versi lama punya celah keamanan yang diketahui
  dan build produksinya berhenti karena itu).
