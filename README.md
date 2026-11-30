# Sistem Pemeringkatan Manhwa Berbasis Tren Aktivitas MangaDex

Repositori ini berisi pipeline batch harian untuk memeringkat manhwa berdasarkan perubahan aktivitas komunitas dan pembaruan chapter di MangaDex. Katalog dibatasi pada karya dengan bahasa asli Korea (`originalLanguage[]=ko`). Bahasa terjemahan tidak menjadi filter karena pipeline hanya memakai metadata numerik, bukan teks chapter atau komentar.

## Data yang diambil

- `GET /manga`: identitas, judul, status, tahun, tag, dan content rating;
- `GET /statistics/manga`: follows, rating, jumlah vote jika tersedia, dan `repliesCount`;
- `GET /chapter`: volume, nomor chapter, bahasa terjemahan, `publishAt`, dan jumlah halaman.

`repliesCount` hanya dipakai sebagai volume aktivitas komunitas, bukan analisis sentimen. Chapter dari bahasa atau grup berbeda dideduplikasi berdasarkan manga, volume, dan nomor chapter. `publishAt` paling awal dipertahankan sebagai waktu pertama kali chapter tersedia di MangaDex; nilai ini bukan tanggal rilis resmi di Korea.

### Cohort pengamatan tetap

Target pengamatan adalah **1.000 ID tetap**. Konfigurasi memuat seluruh 200 ID dari cohort sebelumnya sebagai daftar awal. Ketika histori dipulihkan dari DVC, pipeline mempertahankan semua ID pada daftar tersimpan dan melengkapinya hingga 1.000 dengan kandidat katalog Korea ber-rating `safe`/`suggestive`, diurutkan menurut pembaruan terbaru. Pencarian dan pengambilan katalog dibagi menjadi halaman maksimal 100 record; statistik juga diambil per 100 ID.

Setelah batch berhasil diolah, daftar lengkap disimpan di `data/metadata/tracked_manga_ids.json` dan dilacak DVC. Run berikutnya memakai daftar tersimpan, sehingga urutan pembaruan katalog tidak mengganti anggota sampel. Menaikkan `catalog_limit` memperluas daftar pada run berikutnya; menurunkannya di bawah jumlah ID tersimpan ditolak. Jika kandidat tidak cukup, ID katalog/statistik hilang, atau pengolahan gagal, daftar tersimpan tidak diganti. ID lama dipertahankan selama perluasan, dan snapshot tanggal sebelumnya tetap digabungkan ke histori.

Angka 1.000 merupakan target praktis pengumpulan, bukan hasil perhitungan keterwakilan populasi. Ketersediaannya mengikuti filter API; pipeline gagal dengan jumlah ID yang berhasil ditemukan jika kandidat tidak mencukupi. Metadata chapter tetap dibatasi 20 record terbaru per ID per run. Semua request API diberi jeda 0,25 detik, termasuk pencarian kandidat, katalog, statistik, chapter, dan percobaan ulang.

### Pertumbuhan menuju 6.000 baris processed

Baris supervised hanya tersedia setelah ID yang sama memiliki snapshot pada `t-7`, `t`, dan `t+7`. Judul tambahan mulai membentuk histori sejak pengambilan pertamanya; pipeline tidak mengisi mundur jumlah followers. Satu judul menghasilkan paling banyak satu baris per tanggal acuan. Menjalankan ulang pipeline pada tanggal yang sama memperbarui snapshot tanggal itu, bukan menambah tanggal pengamatan.

Untuk N judul yang seluruhnya mulai diamati bersamaan dan berhasil diambil setiap hari, D tanggal pengamatan berturut-turut menghasilkan `N × max(D - 14, 0)` baris processed. Dengan 1.000 judul, jendela pertama tersedia pada tanggal pengamatan ke-15; enam tanggal acuan menghasilkan 6.000 baris pada pengamatan ke-20. Histori 200 ID lama dapat mempercepat pencapaian total tersebut. Ini proyeksi kelengkapan waktu, bukan jaminan performa model atau jadwal tanpa kegagalan API.

Pantau `valid_manga` dan `feature_rows` pada manifest yang dicetak langkah **Run daily pipeline with live MangaDex data** di Actions. Setelah perluasan berhasil, target `valid_manga` adalah 1.000; `feature_rows` menunjukkan jumlah processed aktual. Manifest juga tersedia di `data/metadata/manifest.json` pada artifact run. Workflow tetap memulihkan histori dari DVC, menyimpan dataset ke Google Drive, dan memperbarui pointer pada `data-snapshots`. Pengambilan harian berlanjut setelah 6.000 baris tercapai.

## Alur data

```text
MangaDex API
    ↓
raw JSON bertanggal
    ↓
validasi dan deduplikasi
    ↓
snapshot harian + riwayat chapter
    ↓
fitur temporal dan target t+7
```

Pipeline menghasilkan fitur pertumbuhan follows, perubahan `repliesCount` dan rating, jumlah chapter unik tujuh hari, recency, serta rata-rata interval pembaruan. Dataset supervised baru berisi baris setelah snapshot t-7 dan t+7 tersedia.

## Menjalankan pipeline

Gunakan Python 3.10 atau lebih baru dari terminal Codespaces, Dev Container, atau lokal. Ingestion dan transformasi memakai standard library; DVC dengan backend Google Drive diperlukan untuk memulihkan dan menyimpan versi dataset. Jalankan dari root repository:

```bash
python -m pip install -r requirements.txt
dvc pull
```

`dvc pull` memerlukan konfigurasi OAuth lokal atau secrets pada Actions, seperti dijelaskan di bawah. Setelah histori dipulihkan:

```bash
python -m src.run_pipeline --require-live-api
```

Mode live tidak pernah beralih diam-diam ke fixture. Gangguan koneksi dan HTTP 429 dicoba maksimal tiga kali; HTTP error selain 429 langsung menghentikan proses. Jika pengambilan gagal, pipeline tidak menerbitkan versi processed baru.

Untuk pengujian lokal tanpa jaringan:

```bash
python -m src.run_pipeline --offline --output-root tmp/offline-data
```

Fixture offline hanya untuk pengujian dan ditandai dengan `catalog_source: offline_fixture` pada manifest.

## Modul pipeline

Pipeline dibagi menjadi modul pengambilan, validasi, transformasi, dan eksekusi:

| Tahap | Modul | Tanggung jawab |
|---|---|---|
| Ingestion | `src/ingest.py` | Mengambil katalog, statistik, dan chapter melalui API dengan `urllib.request`; menyimpan raw JSON. |
| Prapemrosesan | `src/validate.py` | Memvalidasi record, menyeragamkan kolom, serta menghapus duplikasi chapter lintas bahasa dan grup. |
| Transformasi | `src/transform.py` | Menggabungkan snapshot harian dan riwayat chapter, lalu menghitung fitur temporal ketika histori mencukupi. |
| Eksekusi otomatis | `src/run_pipeline.py` | Menjalankan ingestion dan prapemrosesan berurutan dengan konfigurasi yang sama. |

Data yang diolah berupa metadata numerik dan waktu. Rating, jumlah vote, tahun, dan informasi chapter yang tidak tersedia tetap kosong; nilai tersebut tidak diisi angka nol atau dibuat-buat. `comments` yang kosong dipetakan menjadi `replies_count = 0`. Record yang melanggar aturan validasi dipisahkan ke karantina pada batch yang lolos quality gate. Batch ditolak jika tidak ada manga valid atau rasio record invalid melebihi 5 persen.

### Simulasi pengambilan berulang

Jalankan perintah berikut dua kali pada tanggal yang sama:

```bash
python -m src.run_pipeline --require-live-api --output-root tmp/live-data
python -m src.run_pipeline --require-live-api --output-root tmp/live-data
```

Setiap eksekusi membuat tiga raw JSON baru dengan pola:

```text
raw/{catalog,statistics,chapters}/YYYY-MM-DD/{jenis}-HHMMSS.ffffffZ-{uuid}.json
```

Waktu menggunakan UTC. UUID membedakan run sekalipun pembacaan jamnya identik. `run_id` yang sama tercatat pada ketiga raw JSON dan manifest batch. Penulisan memakai file sementara sebelum dipindahkan secara atomik. File raw lama, termasuk format lama seperti `catalog.json`, tetap dipertahankan.

Setelah dua run berhasil pada direktori output baru, terdapat enam raw JSON. Pada tabel interim, pasangan `snapshot_date` dan `manga_id` tetap unik: observasi tanggal yang sama diperbarui oleh batch valid terbaru, sedangkan observasi tanggal sebelumnya tetap tersimpan. Riwayat chapter digabung dan dideduplikasi. Manifest dan quality report pada direktori output menunjukkan batch terbaru.

Untuk simulasi tanpa jaringan, ganti `--require-live-api` dengan `--offline` dan gunakan output terpisah seperti `tmp/offline-data`. Folder `tmp/` tidak dilacak Git agar fixture tidak tercampur dengan sampel live yang dikumpulkan.

### Kesiapan data untuk continual learning

Prapemrosesan sudah menghasilkan snapshot harian dan riwayat chapter meskipun `manga_trend_features.csv` masih berisi header. Satu baris supervised baru ditulis jika judul yang sama memiliki snapshot `t-7`, `t`, dan `t+7`. Karena itu, data awal memerlukan rentang minimal 14 hari antara snapshot pertama dan terakhir. Pipeline ini menyiapkan data untuk pelatihan berikutnya; pelatihan ulang model belum dijalankan oleh workflow ingestion.

## Hasil utama

- `data/raw/{catalog,statistics,chapters}/YYYY-MM-DD/`: respons API asli dengan nama file unik per run;
- `data/interim/manga_daily_snapshots.csv`: satu observasi per manga per hari;
- `data/interim/chapter_history.csv`: riwayat chapter unik lintas bahasa;
- `data/processed/manga_trend_features.csv`: fitur yang telah memiliki histori dan target;
- `data/quarantine/`: record yang gagal validasi;
- `data/metadata/quality_report.json`: metrik kualitas batch;
- `data/metadata/manifest.json`: ID run, waktu pengambilan, path raw, sumber, versi schema, jumlah record, dan checksum processed.

## Sampel data

Tiga file `*-sample.json` di `tests/fixtures/mangadex/` merupakan cuplikan data live untuk judul **Save the Earth!** (`0017ab16-4f1f-452a-99d2-5f7dec895a67`), diambil dari snapshot 26 September 2026 pukul 07.35.41 UTC (14.35.41 WIB).

Sumber: [commit 5e56130 pada branch data-snapshots](https://github.com/Silvrado-rio/Projek-MLOps/tree/5e56130ea03ecd7e7d124eeade3e793c2ca4f840/data/raw).

| File | Isi |
|---|---|
| `catalog-sample.json` | Satu record katalog manhwa. |
| `statistics-sample.json` | Statistik untuk ID manhwa yang sama. |
| `chapters-sample.json` | Enam record chapter milik manhwa tersebut yang tersedia dalam batch sumber. |

Record individual dipertahankan sesuai sumber, termasuk nilai null, ID, waktu, dan bahasa. Hanya record manga lain serta metadata pagination dan salinan `pages` gabungan yang tidak disertakan. Field tambahan `sample` mencatat commit, path asal, ID manga, dan metode seleksi. `source: mangadex_api` serta `fetched_at` berasal dari pengambilan asli; sampel ini bukan hasil request baru atau fixture sintetis.

Sampel berukuran kecil agar mudah diperiksa dan digunakan untuk menguji prapemrosesan. Salinan sampel di `tests/fixtures/mangadex/` dilacak Git agar unit test dapat berjalan pada checkout bersih tanpa kredensial DVC atau jaringan. File raw asli dan histori lengkap tetap dikelola DVC. Branch `data-snapshots` menyimpan pointer versi terbaru; commit lama yang memuat data langsung tetap dipertahankan. File sampel menggunakan akhiran `-sample.json`, sedangkan ingestion baru menggunakan nama berisi waktu UTC dan UUID.

Sampel tidak otomatis dimasukkan ke riwayat harian: transformasi membaca file yang ditunjuk manifest ingestion saat berjalan, bukan seluruh JSON di `data/raw/`.

## Otomasi

Workflow `.github/workflows/ingest.yml` berjalan setiap hari pukul 02.10 UTC atau 09.10 WIB. Workflow memasang DVC, memulihkan pointer terbaru dari `data-snapshots`, menjalankan `dvc pull`, menguji pipeline, mengambil observasi live, lalu menjalankan `dvc add` dan `dvc push`. Pointer baru baru di-commit ke branch data setelah upload berhasil. Eksekusi bersamaan diserialkan agar tidak menimpa versi satu sama lain.

Pada migrasi pertama, histori Git lama dipulihkan setelah baseline DVC untuk mempertahankan pengambilan yang terjadi setelah baseline dibuat. Raw dan CSV tidak ditambahkan lagi ke Git; versi selanjutnya menyimpan cache di Drive. Commit lama di branch data tidak dihapus atau ditulis ulang. Hasil dan audit setiap run tersedia sebagai GitHub Actions artifact selama 14 hari.

### Google Drive dan kredensial

Remote default `drive` menggunakan folder Google Drive yang tercantum pada `.dvc/config`. Folder tetap privat. Akun pribadi menggunakan OAuth pengguna, bukan service account tanpa kuota penyimpanan. Buat OAuth client bertipe **Desktop app** pada proyek Google Cloud dengan Drive API aktif dan scope `https://www.googleapis.com/auth/drive` serta `https://www.googleapis.com/auth/drive.appdata`.

Client ID, client secret, dan lokasi kredensial pengguna dikonfigurasi secara lokal. Contoh PowerShell setelah environment variable disiapkan di komputer sendiri:

```powershell
dvc remote modify --local drive gdrive_client_id $env:GDRIVE_CLIENT_ID
dvc remote modify --local drive gdrive_client_secret $env:GDRIVE_CLIENT_SECRET
dvc remote modify --local drive gdrive_user_credentials_file C:/path/private/gdrive-user-credentials.json
dvc push
```

Penggunaan `--local` menyimpan nilai di `.dvc/config.local`, yang diabaikan Git. File OAuth client JSON yang diunduh dari Google berbeda dari file kredensial pengguna yang dibuat setelah login browser. Jangan commit atau menampilkan kedua file tersebut dalam log atau screenshot.

Sebelum menjalankan Actions, tambahkan secrets berikut melalui **Settings → Secrets and variables → Actions**:

| Secret | Nilai |
|---|---|
| `GDRIVE_CLIENT_ID` | `client_id` dari OAuth client Desktop. |
| `GDRIVE_CLIENT_SECRET` | `client_secret` dari OAuth client Desktop. |
| `GDRIVE_CREDENTIALS_DATA` | Seluruh JSON kredensial pengguna hasil login PyDrive2/DVC; bukan JSON OAuth client. |

Status OAuth **Testing** dengan scope Drive menghasilkan refresh token yang berlaku tujuh hari. Untuk pengumpulan berkelanjutan, selesaikan pengaturan Branding, ubah Audience ke **In production**, lalu autentikasi ulang sebelum mengisi secret token. Token tetap dapat dicabut atau kedaluwarsa karena kondisi lain. Aplikasi untuk penggunaan pribadi memiliki pengecualian verifikasi; perubahan status tidak menjamin semua pemeriksaan Google dilewati.

Halaman aplikasi, privasi, dan ketentuan tersedia sebagai HTML statis pada `docs/`. Publikasikan melalui GitHub Pages sebelum memasukkan URL-nya pada Branding. Homepage harus menautkan kedua halaman kebijakan; jika Google meminta verifikasi domain, selesaikan melalui Search Console untuk domain yang dikelola pemilik proyek. Halaman HTML lokal saja belum merupakan URL publik.

Referensi: [remote Google Drive DVC](https://doc.dvc.org/user-guide/data-management/remote-storage/google-drive), [masa berlaku token OAuth](https://developers.google.com/identity/protocols/oauth2), dan [pengaturan Branding Google](https://support.google.com/cloud/answer/15549049?hl=en).

### Penambahan dan audit versi dataset

DVC sudah diinisialisasi pada repository. Versi awal berasal dari commit `a906ada11b838c75663d63d2fe133244a83e3600` di branch data, berisi 850 snapshot harian, 142 ID unik, dan 877 chapter unik. Raw, interim, processed, metadata, serta quarantine masing-masing memiliki pointer `.dvc`; cache lokal dan data aktual diabaikan Git.

Untuk menambah versi di komputer yang sudah diautentikasi:

```bash
dvc pull
python -m src.run_pipeline --require-live-api
dvc add data/raw data/interim data/processed data/metadata data/quarantine
dvc diff --json
dvc status
dvc push
git add data/*.dvc data/.gitignore
git commit -m "data: record the next observation"
```

File raw bertambah pada setiap run sukses. Snapshot tanggal yang sama untuk ID yang sama diperbarui, sehingga demonstrasi penambahan baris harian sebaiknya memakai tanggal UTC berikutnya. Penambahan observasi adalah penambahan dataset; workflow ini belum melatih ulang model.

Untuk membandingkan baseline kode dengan versi terbaru dari Actions:

```bash
git fetch origin main data-snapshots
dvc diff origin/main origin/data-snapshots --json
```

`dvc diff` membandingkan hash dan perubahan file/direktori, bukan jumlah baris CSV. Artifact run memuat `baseline.json`, `growth.json`, `diff.json`, dan `status.txt` pada folder audit: jumlah snapshot, ID unik, serta raw sebelum dan sesudah dicatat terpisah. Output terminal `dvc diff`/`dvc status` dapat dijadikan bukti tangkapan layar setelah dua versi nyata tersedia. Hash baru dan perubahan dataset tidak boleh diklaim sebelum run baru berhasil.

## Pelatihan regresi dan eksperimen MLflow

`train.py` memprediksi `target_growth_next_7d`, yaitu `log(1 + follows[t+7]) - log(1 + follows[t])`. Model awal adalah Ridge Regression dengan tiga nilai alpha: 0.1, 1, dan 10. Baseline momentum menggunakan perubahan log followers tujuh hari sebelumnya. MAE menjadi metrik pemilihan; RMSE, R2, serta NDCG@10 per tanggal dicatat sebagai metrik pendamping. NDCG memakai relevansi `max(target, 0)` dan membandingkan ranking model dengan momentum serta total followers. NDCG dirata-ratakan hanya pada tanggal dengan minimal dua judul dan setidaknya satu pertumbuhan positif; jika tidak ada tanggal yang memenuhi syarat, metrik NDCG tidak diterbitkan dan gate tidak lulus.

### Instalasi dan koneksi data

Codespace baru memasang `requirements-train.txt` melalui konfigurasi dev container. Pada Codespace yang sudah ada, jalankan dari root repository:

```bash
python -m pip install -r requirements-train.txt
python -m pip check
git fetch origin data-snapshots
```

Training membaca CSV dan manifest langsung dari revisi DVC yang dipilih, sehingga pointer/data pada working tree tidak perlu diganti. `--data-rev` diselesaikan menjadi satu commit sebelum semua run; perubahan branch data selama eksperimen tidak mengubah dataset yang sedang dibandingkan. SHA-256 CSV diperiksa terhadap manifest dan dicatat bersama commit data, pointer DVC, commit kode, serta hash skrip training.

Akses Drive perlu dikonfigurasi pada lingkungan yang menjalankan training. **Actions secrets tidak otomatis tersedia di Codespaces.** Tambahkan `GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, dan `GDRIVE_CREDENTIALS_DATA` sebagai Codespaces secrets dengan akses ke repository, lalu buka ulang Codespace agar environment variable tersedia. Gunakan nilai privat yang sama dengan ingestion, tanpa menyalinnya ke Git atau laporan. Pada komputer lokal yang sudah memiliki `.dvc/config.local` dan kredensial OAuth, konfigurasi tersebut dapat langsung digunakan.

Jika memakai Codespaces secrets, simpan konfigurasi client secara lokal:

```bash
dvc remote modify --local drive gdrive_client_id "$GDRIVE_CLIENT_ID"
dvc remote modify --local drive gdrive_client_secret "$GDRIVE_CLIENT_SECRET"
```

Backend Google Drive membaca JSON kredensial dari `GDRIVE_CREDENTIALS_DATA`. Jangan menampilkan nilai environment variable atau isi `.dvc/config.local` dalam screenshot.

### Menjalankan server dan tiga eksperimen

Terminal pertama, Bash Codespaces:

```bash
mlflow server \
  --backend-store-uri sqlite:///mlflow.db \
  --artifacts-destination ./mlartifacts \
  --host 0.0.0.0 --port 5000 \
  --allowed-hosts "localhost,localhost:*,127.0.0.1,127.0.0.1:*,*.app.github.dev"
```

Buka tab **Ports**, pilih port **5000**, pertahankan visibilitas **Private**, lalu pilih **Open in Browser**. Biarkan server berjalan.

Terminal kedua, dari root repository yang sama:

```bash
python train.py --data-rev origin/data-snapshots --register-best
```

Satu perintah menjalankan tiga training run dengan parameter berbeda dan menyimpan model beserta imputer dan scaler melalui `mlflow.sklearn.log_model`. Opsi `--register-best` hanya mendaftarkan Ridge dengan MAE validasi terendah sebagai alias **candidate** jika seluruh gate metrik awal lulus. Registrasi ini belum merupakan deployment. Untuk mengulang versi data yang sama gunakan commit penuh yang tercatat di `output/training/best_model.json`, misalnya:

```bash
python train.py --data-rev dd2545e --alphas 0.1 1 10 --register-best
```

Di Windows, instalasi training bisa diisolasi tanpa aktivasi PowerShell:

```powershell
.\.venv\Scripts\python.exe -m venv .venv-train
.\.venv-train\Scripts\python.exe -m pip install -r requirements-train.txt
# Terminal pertama:
.\.venv-train\Scripts\mlflow.exe server --backend-store-uri sqlite:///mlflow.db --artifacts-destination ./mlartifacts --host 127.0.0.1 --port 5000
# Terminal kedua:
.\.venv-train\Scripts\python.exe train.py --data-rev origin/data-snapshots --register-best
```

### Pembagian waktu dan batas interpretasi

Tanggal validasi default adalah tanggal fitur terbaru; `--validation-start YYYY-MM-DD` dapat memilih batas lain. Training hanya memakai baris yang `snapshot_date + 7 hari <= awal validasi`. Label yang berakhir pada tanggal awal validasi dianggap tersedia setelah snapshot hari tersebut diterima. Baris di antara training dan validasi disisihkan. Imputer median, indikator missing, dan scaler di-fit hanya pada training. `rating_votes` tidak dipakai karena belum tersedia; Bayesian rating digunakan sebagai fitur rating.

Versi 16 Oktober 2026 (`dd2545e`) mempunyai 98 baris dari 50 judul. Pembagian default: 26 training (2 Oktober), 22 disisihkan (3-4 Oktober), dan 50 validasi (9 Oktober). Karena validasi juga digunakan untuk memilih alpha dan belum ada test set independen, metrik adalah hasil eksploratif. Lebih banyak tanggal diperlukan sebelum membuat klaim generalisasi. Nilai kosong chapter berarti metadata observasi tidak mencukupi, bukan otomatis nol aktivitas.

Target awal proyek adalah MAE 10% lebih rendah dari momentum dan NDCG@10 lebih tinggi dari momentum serta popularitas. Hasil pemeriksaan metrik dicatat sebagai `meets_initial_metric_gate`; `deployment_ready` tetap `false` karena evaluasi independen belum tersedia. Model terbaik di antara tiga kandidat tidak harus mengungguli baseline.

### Hasil dan bukti eksperimen

- `output/training/comparison.csv`: perbandingan parameter dan metrik tiga run.
- `output/training/best_model.json`: parameter terpilih, provenance data, pembagian waktu, metrik, serta versi Model Registry.
- `output/training/predictions-alpha-*.csv`: prediksi validasi, target aktual, dan baseline.
- `output/training/metric_comparison.png`: grafik MAE dan RMSE dibandingkan momentum; juga disimpan pada artifact run terbaik.
- `mlflow.db` dan `mlartifacts/`: database dan artefak MLflow lokal; keduanya diabaikan Git.

Pada MLflow UI, buka eksperimen **manhwa-growth-regression**, tampilkan kolom `alpha`, `validation_mae`, `validation_rmse`, dan `validation_ndcg_at_10`, lalu pilih tiga run untuk **Compare**. Bukti yang berguna: daftar tiga run, grafik perbandingan metrik, detail parameter/model, serta halaman **Models** yang memperlihatkan versi kandidat. Screenshot tidak boleh diisi dengan metrik contoh.

Simpan backup database dan artefak sebelum menghapus Codespace. Setelah training selesai dan server dihentikan dengan Ctrl+C:

```bash
tar -czf output/mlflow-backup.tar.gz mlflow.db mlartifacts output/training
```

Unduh arsip tersebut melalui Explorer Codespaces. Hasil MLflow tidak otomatis diunggah ke remote DVC. Pengambilan harian tetap berjalan terpisah pada workflow ingestion; menjalankan training tidak memanggil API MangaDex atau memperbesar cohort.

Referensi: [MLflow Tracking](https://mlflow.org/docs/latest/tracking/), [Model Registry](https://mlflow.org/docs/latest/ml/model-registry/workflow/), [evaluasi temporal scikit-learn](https://scikit-learn.org/stable/modules/cross_validation.html).

## Model Registry dan simulasi inferensi

`python -m src.model_registry` membandingkan model terpilih sebelumnya dengan Ridge yang dilatih ulang pada revisi DVC tertentu. Keduanya dievaluasi pada baris validasi temporal yang sama. Model pembaruan memakai alpha 20 secara default; data training dan alpha sama-sama berubah, sehingga perbedaan hasil tidak dapat diatribusikan hanya kepada alpha.

Registry `manhwa-growth-ridge-serving` menyimpan kedua versi secara terpisah dari Registry eksperimen `manhwa-growth-ridge`. Model dengan MAE validasi terkecil dipilih, kemudian dipindahkan berurutan dari `None` ke `Staging` dan `Production`. Stage dipakai untuk simulasi inferensi; tag `simulation_only=true` dan `deployment_ready=false` tetap dipertahankan karena belum ada evaluasi test independen. Alias `production` juga menunjuk versi yang dipilih. Stage MLflow sudah deprecated, tetapi masih tersedia pada MLflow 3.5.1; lihat [Model Registry workflows](https://mlflow.org/docs/latest/ml/model-registry/workflow/).

Pada verifikasi 4 November 2026, versi aktif untuk simulasi inferensi adalah **versi 2**, Ridge `alpha=20`, melalui `models:/manhwa-growth-ridge-serving/Production` atau alias `models:/manhwa-growth-ridge-serving@production`. Dataset evaluasi adalah revisi `3af01f5` (3 November; 5.548 baris processed). Kedua versi dibandingkan pada 1.000 baris validasi bertanggal acuan 27 Oktober. Versi 1 mempertahankan artefak terbaik eksperimen sebelumnya (Ridge `alpha=10`, data training `dd2545e`); versi 2 dilatih menggunakan 1.148 baris yang labelnya tersedia pada batas waktu validasi. Sebanyak 3.400 baris lain disisihkan untuk pembagian ini.

| Model | MAE validasi | RMSE validasi | R2 validasi | NDCG@10 |
|---|---:|---:|---:|---:|
| Versi 1, alpha 10 | 0.039244 | 0.062331 | -0.856705 | 0.446112 |
| Versi 2, alpha 20 | 0.020615 | 0.040170 | 0.228843 | 0.693491 |
| Momentum | 0.010339 | 0.057893 | -0.601731 | 0.484580 |

Versi 2 dipilih karena MAE lebih rendah daripada versi 1 pada validasi yang sama, turun sekitar 47,47%. MAE momentum masih lebih baik; registrasi ke Production hanya memenuhi simulasi pemuatan model, bukan kelulusan seluruh sasaran performa. Pemuatan melalui stage Production telah menghasilkan lima prediksi finite yang cocok dengan prediksi validasi tersimpan. Metadata DVC merekam hasil, urutan transisi stage, dan batas interpretasi tersebut.

Jalankan server MLflow dan konfigurasi akses DVC seperti bagian sebelumnya. Model sumber `models:/manhwa-growth-ridge/2` harus tersedia pada server yang sama. Dari root repository:

```bash
python -m src.model_registry register --data-rev 3af01f5
python -m src.model_registry promote --stage Staging
python -m src.model_registry promote --stage Production
python -m src.model_registry verify
dvc add models/registry
dvc push models/registry.dvc
```

Perintah registrasi menolak menimpa siklus yang sudah ada. Untuk percobaan terpisah, pilih nama model dan lokasi metadata baru, misalnya `python -m src.model_registry --record models/another-registry/active_model.yaml register --model-name another-serving-model --data-rev 3af01f5`. Nomor versi ditetapkan MLflow pada setiap Registry, bukan dipilih manual.

Metadata `models/registry/active_model.yaml` memuat nama dan versi model, stage, transisi bertanggal, URI inferensi, run ID, parameter, revisi dan checksum dataset training/evaluasi, pembagian waktu, metrik perbandingan, serta hasil verifikasi inferensi. DVC menyimpan konten metadata ke remote Drive; Git menyimpan `models/registry.dvc` dan aturan ignore. Ini menghubungkan versi model ke data asal tanpa memasukkan database MLflow ke Git.

Verifikasi memuat `models:/manhwa-growth-ridge-serving/Production` melalui `mlflow.pyfunc.load_model`. Sebelum inferensi, skrip memeriksa bahwa hanya ada satu versi pada stage Production dan versinya cocok dengan metadata serta pemenang perbandingan. Lima prediksi diperiksa agar finite dan sama dengan hasil validasi yang tercatat di MLflow. Pemeriksaan tersebut menguji jalur pemuatan dan prediksi; tidak mengukur latensi layanan atau membuktikan kemampuan generalisasi. Stage adalah mekanisme pemilihan versi, bukan pengaturan izin akses terhadap artefak.

Registry dan artefak MLflow berada pada server lokal. `dvc pull models/registry.dvc` memulihkan metadata, bukan otomatis membuat ulang database Registry atau mengunggah artefak model MLflow ke Drive. Untuk berpindah lingkungan, pulihkan backup database dan `mlartifacts/` pada server tujuan. Pada tampilan Models yang baru, tag `lifecycle_stage` dan alias `production` membantu menampilkan status; tampilan Registry lama juga memperlihatkan kolom stage.

## Pengujian

```bash
python -m unittest discover -s tests -v
```

Pemeriksaan training memerlukan `requirements-train.txt`; jika library tersebut belum dipasang, dua pemeriksaan training dilewati dan pengujian ingestion tetap berjalan. Dengan environment training:

```bash
python -m unittest tests.test_training -v
```

Pengujian memastikan kegagalan jaringan tidak memakai fixture, filter katalog hanya memilih bahasa asli Korea, dan duplikasi chapter lintas bahasa mempertahankan waktu ketersediaan paling awal. Uji pengambilan berulang juga memeriksa raw lama tidak berubah meskipun waktu pengambilan sama, snapshot tanggal sebelumnya tetap tersedia, serta satu judul tidak berulang pada tanggal yang sama di interim.

Untuk memverifikasi prapemrosesan sampel saja:

```bash
python -m unittest tests.test_pipeline.PipelineTest.test_committed_live_sample_can_be_preprocessed_repeatedly -v
```

Pengujian memproses ketiga file sampel dua kali di direktori sementara tanpa jaringan. Raw tidak berubah, snapshot harian tidak berlipat, dan checksum processed tetap sama. Nilai `rating_votes` yang tidak disediakan API tetap kosong. File fitur belum memiliki baris karena sampel hanya mencakup satu tanggal.

Proyek ini menggunakan API publik MangaDex, tidak menampilkan isi chapter, dan tidak dimonetisasi. MangaDex tetap harus dicantumkan sebagai sumber data.


## LK-08: Code as a Trigger

Workflow `.github/workflows/mlops-automation.yaml` berjalan pada push ke `main` atau pull request menuju `main`. Job `test` menjalankan `python -m pytest -q -ra`; job pipeline hanya dimulai jika seluruh test lulus. PR dari fork hanya mendapat unit test karena tidak memiliki secrets DVC. PR dari branch repositori ini menjalankan seluruh pipeline.

Pipeline mengambil SHA terbaru `data-snapshots` satu kali, kemudian `train.py --independent-test` membaca processed dan manifest langsung dari DVC pada SHA tersebut. Sumber wajib API MangaDex dan checksum harus cocok. Model, imputer, scaler, parameter, revisi kode/data, prediksi, dan metrik dicatat di MLflow 3.5.1. Tidak ada penggantian data live dengan fixture untuk training proyek.

Tanggal fitur terbaru menjadi test yang tidak digunakan memilih alpha. Validasi adalah tanggal fitur terbaru yang label tujuh harinya sudah tersedia pada awal test. Training hanya memuat label yang sudah tersedia pada awal validasi; baris di antaranya dipurge. Alpha dipilih berdasarkan MAE validasi, kemudian model terpilih dievaluasi pada test satu kali tanpa refit. Jendela ini mengikuti waktu, bukan random split.

`python -m src.automation evaluate` menghitung ulang metrik dari `test_predictions.csv` dan menerapkan LK-01: MAE <= 0.9 kali MAE momentum, NDCG@10 > momentum, dan NDCG@10 > total follows. Ketiga syarat wajib lulus. Metrik ranking yang tidak tersedia membuat model ditolak; prediksi nonfinite, data tidak konsisten, dan kebocoran waktu membuat job gagal. Baseline MAE nol tidak dapat memenuhi perbaikan relatif dan ditolak. Threshold tidak diubah berdasarkan hasil test.

Evaluasi yang selesai menghasilkan verdict `PASSED` atau `REJECTED`, `evaluation.json`, tabel pemeriksaan di Actions summary, dan tag MLflow. Job evaluasi sukses berarti proses pemeriksaan selesai, bukan otomatis berarti model diterima. Verdict `REJECTED` memberi warning dan melewati registrasi; model aktif sebelumnya dipertahankan. Kegagalan teknis tetap membuat workflow gagal.

Hanya verdict `PASSED` menjalankan `python -m src.automation register`. Perintah ini menghitung ulang gate, memeriksa bahwa evaluasi belum berubah, mendaftarkan model ke `manhwa-growth-ridge-automation`, memindahkan versinya ke Staging, dan membaca kembali status dari Registry. Alias `staging` serta tag lineage disimpan. `deployment_ready=false` tetap berlaku: satu tanggal test belum membuktikan kesiapan produksi. Stage dipakai sesuai tugas pada MLflow 3.5.1; stage sudah deprecated pada MLflow dan alias juga disediakan.

Runner menggunakan server MLflow terpisah di port 5001, bukan server lokal pengembang. Setelah server berhenti, database SQLite dan seluruh artefak model yang diterima disimpan sebagai `models/automation.dvc` ke remote Drive yang sudah ada. Branch `automation-registry` menyimpan pointer ini dan diperbarui hanya setelah model lolos; run berikutnya memulihkan Registry tersebut sebelum training. Branch dibuat otomatis saat model pertama kali lolos. Job pipeline diserialisasi agar versi Registry tidak saling menimpa. Workflow tidak mengubah Registry simulasi LK-07 atau mempromosikan model ke Production.

Bukti setiap run (termasuk penolakan) tersedia pada artifact `lk08-evidence-<run_id>-<attempt>` selama 90 hari: JSON evaluasi, perbandingan alpha, prediksi, grafik, log server, database MLflow, dan artefak model. Hasil pytest disimpan terpisah sebagai JUnit XML. Registry model yang diterima tersimpan di DVC melampaui retensi artifact Actions. Untuk pemulihan, ambil pointer `models/automation.dvc` dari branch `automation-registry`, jalankan `dvc pull models/automation.dvc`, lalu mulai server dari root repositori:

```powershell
python -m mlflow server --backend-store-uri sqlite:///models/automation/mlflow.db --artifacts-destination models/automation/mlartifacts --host 127.0.0.1 --port 5001 --workers 1
```

Secrets yang diperlukan sama dengan ingestion: `GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, dan `GDRIVE_CREDENTIALS_DATA`. Nilai credentials tidak dimasukkan ke Git, laporan, atau artifact.

Unit test meliputi pemisahan waktu, penolakan gate, metrik ranking tidak tersedia, label belum matang, prediksi invalid, serta larangan registrasi model yang ditolak. Integration test membuat Registry MLflow SQLite sementara, mendaftarkan fixture ke Staging, membaca status, dan memuat model kembali. Fixture ini hanya menguji jalur penerimaan; bukan bukti performa model proyek.

Simulasi LK-08 dilakukan melalui perubahan kecil daftar alpha di `train.py` setelah workflow ditambahkan ke PR. Bukti pemicu adalah event `pull_request` pada run untuk commit tersebut, bukan menjalankan tombol Run workflow secara manual.

## LK-09: Orkestrasi API dan MLflow dengan Docker Compose

Konfigurasi historis LK-09 disimpan di `docker-compose.lk09.yaml`; konfigurasi utama kini untuk LK-10.

Prasyarat: Docker Engine/Desktop yang aktif dan plugin Docker Compose v2 atau lebih baru.
Pada komputer pengembangan ini Docker tersedia di Ubuntu WSL; buka terminal Ubuntu
lalu jalankan `cd /mnt/c/Projek-MLOps`. Perintah di bawah dijalankan dari root proyek.

Jalankan seluruh sistem dengan satu perintah:

```bash
docker compose -f docker-compose.lk09.yaml up -d
```

Compose membangun image pada pemakaian pertama. Sesudah mengubah kode atau model,
gunakan `docker compose -f docker-compose.lk09.yaml up -d --build`. Tunggu hingga kedua layanan sehat:

```bash
docker compose -f docker-compose.lk09.yaml up -d --wait --wait-timeout 180
docker compose -f docker-compose.lk09.yaml ps
```

| Layanan | Akses dari host | Fungsi dan penyimpanan |
| --- | --- | --- |
| `mlflow-server` | http://localhost:5001 | Tracking, registry, dan penyajian artefak; SQLite serta artefak berada pada named volume `mlflow-data` di `/mlflow`. |
| `api-service` | http://localhost:8000/docs | API inferensi; mengambil model melalui `http://mlflow-server:5000`, tanpa volume model bersama. |

Keduanya bergabung ke custom bridge network `model-network`. Alamat antarkontainer
menggunakan nama layanan dan port internal 5000. Port 5001 hanya untuk akses MLflow
dari host. Port host diikat ke localhost untuk demonstrasi lokal.
API menggunakan `depends_on` dengan `condition: service_healthy`. Healthcheck MLflow
menunggu alias model tersedia, sehingga API dimulai setelah server dan model siap.

Model demo berasal dari **LK-07 `manhwa-growth-ridge-serving` versi 2**, Ridge alpha 20.
Artefak kecilnya disertakan dalam `models/serving/model` agar checkout baru bisa
dijalankan tanpa kredensial Drive atau server MLflow lama. `provenance.json` menyimpan
revisi data, run asal, dan SHA-256 model. Pada startup pertama, `bootstrap_model.py`
mengunggah artefak tersebut ke server Compose dan mendaftarkannya sebagai
`manhwa-growth-ridge-compose` dengan alias `demo`. Nomor versi pada registry Compose
dimulai dari 1; ini impor model LK-07 versi 2, bukan model hasil training baru.
Startup berikutnya memakai versi yang sama jika checksum cocok.

Image API tidak memuat bundel model. Saat startup, API mengunduh model dari MLflow
melalui HTTP, memeriksa checksum berkas terhadap nilai yang dikunci di Compose,
lalu memuat pipeline yang sudah mencakup imputer, scaler, dan Ridge. `/health`
menampilkan tracking URI, versi, lokasi artefak, checksum, dan waktu pemuatan.
Model ini tetap `simulation_only=true` dan `deployment_ready=false`.

### Uji inferensi dan komunikasi

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/predict \
  -H 'Content-Type: application/json' \
  --data-binary @configs/predict-example.json
python3 scripts/verify_compose.py
docker compose -f docker-compose.lk09.yaml logs api-service
```

Skrip verifikasi hanya memakai standard library Python pada host. Skrip menjalankan
request dari dalam kontainer API untuk menguji DNS `mlflow-server`, endpoint health
MLflow, identitas model, tiga prediksi contoh, serta HTTP 422 untuk input invalid.
Contoh input berasal dari input example artefak LK-07; nilai prediksi referensi
berada pada `models/serving/expected-predictions.json`.
Target keluaran adalah perubahan log followers tujuh hari berikutnya,
`log(1 + follows[t+7]) - log(1 + follows[t])`, bukan jumlah followers langsung.

### Uji persistensi dan penghentian

```bash
docker compose -f docker-compose.lk09.yaml down
docker compose -f docker-compose.lk09.yaml up -d --wait --wait-timeout 180
python3 scripts/verify_compose.py
```

`down` menghapus kontainer dan jaringan proyek; named volume tetap disimpan.
Periksa bahwa versi, checksum model, serta prediksi tetap sama dan log MLflow
menampilkan `model_reused`. Gunakan `docker compose -f docker-compose.lk09.yaml stop` untuk menghentikan
layanan tanpa menghapus kontainernya. **Jangan gunakan `down -v` jika metadata
dan artefak masih diperlukan**, karena opsi tersebut menghapus volume.

Pengujian kontrak dan artefak secara lokal:

```bash
python -m pip install -r requirements-serving.txt -r models/serving/model/requirements.txt
python -m unittest tests.test_serving -v
```

Referensi: [urutan startup dan healthcheck Docker Compose](https://docs.docker.com/compose/how-tos/startup-order/),
[jaringan Compose](https://docs.docker.com/compose/how-tos/networking/),
[MLflow Tracking Server](https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/).


## LK-10: MLflow Models serving dan tiga replika

Konfigurasi utama `docker-compose.yaml` menjalankan satu MLflow tracking
server dan tiga replika **server model bawaan MLflow**, kini ditambah monitoring
seperti dijelaskan pada bagian terakhir. API LK-10 menggunakan
`POST /invocations`, bukan `/predict` atau `/docs` milik FastAPI LK-09.
Konfigurasi LK-09 tetap tersedia melalui `docker-compose.lk09.yaml`.

### Persiapan registry dan image

Jalankan dari terminal Ubuntu WSL pada komputer ini:

```bash
cd /mnt/c/Projek-MLOps
# Hentikan LK-09 bila masih berjalan; volume tidak dihapus.
docker compose -f docker-compose.lk09.yaml down
bash scripts/build_mlflow_image.sh
docker compose up -d --wait --wait-timeout 180
docker compose ps
```

Skrip build menyalakan tracking server dan memakai MLflow yang sudah terpasang
pada image tracking untuk menjalankan perintah resmi berikut:

```bash
mlflow models build-docker \
  --model-uri models:/manhwa-growth-ridge-compose/Production \
  --name manhwa-growth-mlflow:lk10 --env-manager local
```

Helper build sementara memakai socket dan CLI Docker host agar perintah MLflow
bisa membangun image pada Docker Engine yang sama. Helper dihapus setelah build;
kontainer model yang melayani prediksi tidak memperoleh socket Docker.
Image hasil `build-docker` sudah berisi model dan dependency-nya, lalu melayani
model pada port internal 8080. Endpoint tidak mengambil model ulang setiap request.

Pada registry Compose, bootstrap memeriksa checksum model LK-07 dan menerapkan
urutan `None -> Staging -> Production` untuk simulasi LK-10. Alias `production`
menunjuk versi yang sama. MLflow 3.5.1 dipertahankan karena menyediakan stage
sesuai tugas, meskipun stage sudah deprecated. Registry dan volume LK-07 asli
berada terpisah dari registry Compose ini.

Paket serving mengunci FastAPI 0.118.0 dan Starlette 0.48.0 karena scoring server
MLflow 3.5.1 menggunakan decorator `.route` yang sudah tidak tersedia pada pasangan
versi terbaru. SQLAlchemy 2.0.44 juga dikunci. Jika hash requirements berubah,
bootstrap mendaftarkan paket baru dengan bobot model yang sama sebelum memindahkan
stage; versi lama tetap ada. `model.pkl` tetap memiliki SHA-256
`93caa96942901a8559c0f2719d9129a813541dd790d403d885c1c7e582ff1f11`.
Tag `simulation_only=true` dan `deployment_ready=false` tetap berlaku; status
Production untuk tugas ini tidak menggantikan performance gate LK-08.

### Serving lokal sebelum kontainerisasi

Di Codespaces/Linux dengan Python 3.12 dan MLflow terpasang, jalankan setelah
tracking server tersedia. `.devcontainer` sudah menyiapkan dependency serta port
5001 (tracking) dan 5002 (serving lokal).

```bash
export MLFLOW_TRACKING_URI=http://127.0.0.1:5001
mlflow models serve \
  --model-uri models:/manhwa-growth-ridge-compose/Production \
  --env-manager local --host 0.0.0.0 --port 5002 --workers 1
```

Pada komputer Windows ini, MLflow lokal tersedia di `.venv-train`, sementara Docker
tersedia di Ubuntu WSL. Untuk tahap lokal, buka **PowerShell Windows** dan jalankan:

```powershell
cd C:\Projek-MLOps
.\.venv-train\Scripts\Activate.ps1
python -m pip install -r requirements-serving.txt -r models/serving/model/requirements.txt
$env:MLFLOW_TRACKING_URI='http://127.0.0.1:5001'
mlflow models serve --model-uri models:/manhwa-growth-ridge-compose/Production --env-manager local --host 127.0.0.1 --port 5002 --workers 1
```

Pada terminal Windows kedua, uji input/output menggunakan curl executable:

```powershell
curl.exe -sS http://127.0.0.1:5002/invocations -H "Content-Type: application/json" --data-binary "@configs/mlflow-invocations.json"
```

Hentikan server lokal dengan Ctrl+C. Pengujian dalam implementasi ini dilakukan
pada Windows untuk tahap lokal serta Ubuntu WSL untuk Docker; **belum merupakan
bukti eksekusi di Codespaces**. Bila Codespaces diwajibkan, jalankan instruksi Linux
di atas di Codespaces dan ambil screenshot dari lingkungan tersebut.

### Mengakses tiga replika

Konfigurasi default menggunakan:

```yaml
api-service:
  image: manhwa-growth-mlflow:monitoring
  ports:
    - target: 8080
      host_ip: 127.0.0.1
  deploy:
    replicas: 3
```

Port host dipilih otomatis untuk setiap replika sehingga tidak terjadi benturan.
Temukan port replika pertama lalu kirim request (Ubuntu WSL/Linux):

```bash
docker compose port --index 1 api-service 8080
API_URL="http://$(docker compose port --index 1 api-service 8080)"
curl -sS "$API_URL/ping"
python3 -c 'import json; print(json.dumps(json.load(open("configs/mlflow-invocations.json"))))'
curl -sS "$API_URL/invocations" \
  -H 'Content-Type: application/json' \
  --data-binary @configs/mlflow-invocations.json
python3 scripts/verify_lk10.py
```

Gunakan `--index 2` atau `--index 3` untuk endpoint replika lainnya. Contoh payload
memakai `dataframe_split` dengan 11 fitur dalam urutan signature model. Keluaran
berupa `{"predictions": [...]}` dengan tiga nilai perubahan log followers tujuh
hari berikutnya. Nilai referensi ada di `models/serving/expected-predictions.json`.
Skrip verifikasi memeriksa jumlah kontainer, healthcheck, `/ping`, checksum model
pada setiap kontainer, dan kesesuaian prediksi setiap endpoint. Skrip juga mengirim
empat request per replika melalui enam worker klien secara bersamaan.

### Mengubah jumlah replika secara dinamis

```bash
# Simulasikan penambahan kapasitas menjadi empat instansi.
docker compose up -d --scale api-service=4 --wait --wait-timeout 180
python3 scripts/verify_lk10.py --replicas 4
# Kembalikan ke tiga sesuai luaran tugas.
docker compose up -d --scale api-service=3 --wait --wait-timeout 180
python3 scripts/verify_lk10.py --replicas 3
```

Override `--scale` berlaku pada perintah tersebut; nilai default manifest tetap 3.
Port host dapat berubah setelah kontainer dibuat ulang, sehingga periksa kembali
`docker compose port`. Sistem ini mengekspos endpoint terpisah untuk setiap
replika, tanpa load balancer bersama. Pengujian request bersamaan membuktikan fungsi
layanan, bukan benchmark throughput atau bukti peningkatan performa. Seluruh replika
masih berjalan pada satu Docker host.

### Bukti dan penghentian

Screenshot input/output API: tampilkan `cat configs/mlflow-invocations.json` dan
hasil request `curl` pada terminal yang sama. Screenshot replikasi: tampilkan
`docker compose ps` dengan tiga kontainer `api-service` berstatus healthy.
Simpan laporan dan gambar di folder dokumen tugas, bukan di dalam kode repositori.

```bash
docker compose down
```

Named volume `manhwa-lk09_mlflow-data` mempertahankan registry dan artefak.
Jangan gunakan `down -v` jika data tersebut masih diperlukan. Ketika kembali ke
LK-09, hentikan LK-10 terlebih dahulu karena keduanya menggunakan port tracking
5001 dan volume registry yang sama.

Referensi: [MLflow Models local serving](https://mlflow.org/docs/latest/ml/deployment/deploy-model-locally/),
[MLflow build-docker](https://mlflow.org/docs/latest/api_reference/cli.html#mlflow-models-build-docker),
[port dan jaringan Compose](https://docs.docker.com/compose/how-tos/networking/).

## Monitoring operasional dengan Prometheus dan Grafana

`docker-compose.yaml` menambahkan Prometheus dan Grafana pada jaringan yang sama.
Image `manhwa-growth-mlflow:monitoring` diturunkan dari image model hasil
`mlflow models build-docker` sebelumnya. `src/monitoring.py` memakai aplikasi
scoring native MLflow 3.5.1 dan menambahkan instrumentasi, sehingga kontrak
`POST /invocations`, `/ping`, serta bobot model tetap sama. Setiap replika memakai
satu proses Uvicorn agar counter dan pengukuran sumber daya sesuai satu instansi.

Jalankan pada **Ubuntu WSL**, dari direktori repositori:

```bash
cd /mnt/c/Projek-MLOps
# Hanya diperlukan jika image dasar manhwa-growth-mlflow:lk10 belum tersedia.
bash scripts/build_mlflow_image.sh
docker compose up -d --build --scale api-service=3 --wait --wait-timeout 240
python3 scripts/verify_lk10.py
docker compose exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
python3 -m scripts.simulate_load --seconds 180 --rps 12 --scenario baseline
python3 -m scripts.verify_monitoring
python3 -m scripts.simulate_load --seconds 180 --rps 12 --scenario shifted
```

Jika image dasar sudah tersedia, lewati skrip build pertama. Simulasi menawarkan
12 request/detik total dan membagikannya bergantian langsung ke tiga endpoint
replika, sekitar 4 request/detik per replika. Ini distribusi dari klien, tanpa
load balancer. Setiap request memuat tiga baris; throughput request berbeda dari
jumlah prediksi. `baseline` memeriksa keluaran terhadap prediksi referensi.
`shifted` menambah `follows_growth_7d` sebesar 10 sebagai stress test sintetis
agar perubahan skor melintasi bucket histogram. Data tersebut tidak
masuk dataset training/evaluasi. Opsi `--output /path/hasil.json` menyimpan hasil
beban atau verifikasi. Hasil ini bukan benchmark kapasitas maksimum.

Buka dari browser Windows setelah layanan healthy:

- [Dashboard Grafana](http://localhost:3000/d/manhwa-operations): datasource dan
  11 panel dimuat otomatis dari `monitoring/grafana/`. Akses anonim dibatasi
  sebagai Viewer dan port host hanya localhost, untuk demonstrasi lokal.
- [Prometheus Targets](http://localhost:9090/targets): job `model` harus memiliki
  tiga target berstatus UP dengan endpoint `/metrics`.
- [Prometheus Alerts](http://localhost:9090/alerts): status aturan peringatan.

`monitoring/prometheus.yml` memakai interval scrape 5 detik dan DNS service
discovery nama `api-service` pada port 8080. Semua alamat replika ditemukan
secara terpisah, termasuk saat IP atau jumlah replika berubah. Label `instance`
berisi IP:port yang dapat berubah setelah kontainer dibuat ulang.

| Metrik | Arti dan visualisasi |
| --- | --- |
| `model_requests_total{status}` | Counter POST `/invocations`, termasuk error. Rate 1 menit menjadi request/detik per replika; healthcheck dan scrape tidak ikut dihitung. |
| `model_inference_seconds` | Histogram durasi `model.predict` per batch; panel P50/P95, tidak termasuk jaringan dan serialisasi HTTP. Quantile merupakan estimasi berdasarkan bucket. |
| `process_cpu_seconds_total` | Rate dikali 100 menjadi persen CPU proses serving terhadap satu core. |
| `process_resident_memory_bytes` | RAM resident (RSS) proses serving. CPU/RAM ini bukan total host atau pengukuran seluruh cgroup kontainer. |
| `model_prediction_score` | Histogram skor per baris: perubahan log followers tujuh hari. Panel quantile dan proporsi kumulatif per bucket menunjukkan pergeseran distribusi keluaran. Nilai negatif valid untuk regresi ini. |

Bucket skor dapat bernilai negatif, sehingga dashboard memakai rate bucket/count
dan tidak memakai `rate(model_prediction_score_sum)`, karena jumlah skor dapat
turun. Prometheus menyimpan data selama tujuh hari pada named volume; pengukuran
tetap dapat dibuka setelah beban selesai dengan memilih rentang waktu pengujian.
Grafik rate akan turun kembali setelah simulasi berakhir.
Quantile histogram dapat menjadi kosong/NaN ketika tidak ada observasi pada
jendela satu menit; jalankan simulasi kembali untuk melihat metrik latensi/skor.

`monitoring/alerts.yml` menyediakan peringatan jika kurang dari tiga replika
terpantau selama 30 detik, P95 inferensi melebihi 100 ms selama satu menit, atau
rasio HTTP 5xx melebihi 5% selama satu menit. Dua ambang terakhir merupakan usulan
demonstrasi, bukan SLA yang ditetapkan di LK-01. Status alert tersedia di
Prometheus; pengiriman notifikasi eksternal belum dikonfigurasi. Alert jumlah
replika mengikuti target tugas tiga instansi, jadi ubah aturan jika target operasi
permanen berbeda.

### Interpretasi model decay

P95 meningkat bersamaan dengan CPU/RAM atau error mengindikasikan gangguan
operasional. Pergeseran quantile atau proporsi bucket skor mengindikasikan
perubahan distribusi prediksi yang perlu diselidiki bersama fitur input. Grafik
tersebut tidak membuktikan penurunan akurasi atau concept drift; perubahan input
yang wajar juga dapat menggeser skor.

Kriteria kualitas proyek pada LK-01 adalah **MAE model <= 0,9 x MAE momentum**
dan **NDCG@10 di atas baseline momentum serta total follows**, bukan akurasi
klasifikasi. Untuk mengonfirmasi model decay, simpan prediksi beserta ID judul,
waktu, dan versi model; setelah label t+7 matang, evaluasi MAE/NDCG@10 pada
kelompok waktu yang sama dan bandingkan dengan baseline. Jika gagal, investigasi
drift/kelengkapan data lalu jalankan ulang evaluasi dan promotion gate sebelum
mengganti model. Dashboard ini belum menghitung MAE/NDCG live karena belum ada
join log prediksi dengan label matang. Model demonstrasi tetap bertag
`simulation_only=true` dan `deployment_ready=false`.

Pengujian lokal (PowerShell, environment proyek):

```powershell
.\.venv-train\Scripts\python.exe -m pip install -r requirements-ci.txt
.\.venv-train\Scripts\python.exe -m pytest -q
```

Pengujian monitoring memeriksa prediksi asli, request gagal, jumlah skor per baris,
dan pengecualian `/ping` serta `/metrics` dari counter inferensi. Verifikasi live
memeriksa target scrape, metrik tiap replika, aturan alert, datasource, dan panel
Grafana. Untuk penghentian gunakan `docker compose down` tanpa `-v` agar volume
registry, Prometheus, dan Grafana dipertahankan.

Referensi: [Prometheus DNS discovery dan konfigurasi scrape](https://prometheus.io/docs/prometheus/latest/configuration/configuration/),
[Prometheus Python client](https://prometheus.github.io/client_python/),
[provisioning Grafana](https://grafana.com/docs/grafana/latest/administration/provisioning/).
