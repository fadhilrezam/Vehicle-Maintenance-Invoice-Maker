# Aplikasi Pembuat Invoice Service Kendaraan Bermotor

Aplikasi bantu berbasis web (berjalan langsung di komputer Anda tanpa perlu internet) untuk mengubah **file Excel RAB** dan **Daftar Plat Kendaraan** menjadi **file Excel Invoice siap cetak** secara otomatis, rapi, dan seimbang.

Aplikasi ini dibuat khusus untuk pekerjaan administrasi berulang: alih-alih memasukkan barang servis satu per satu ke puluhan motor secara manual, Anda cukup mengunggah file RAB dan daftar plat nomor — aplikasi akan memeriksa kebenaran angka, membagi item secara adil ke setiap plat kendaraan, lalu menghasilkan 1 file Excel per termin lengkap dengan **Sheet Rekap** dan **Sheet Invoice untuk masing-masing kendaraan**.

---

## Fitur Utama

- **Otomatis Membagi Item Secara Adil**: Barang servis atau suku cadang (misalnya ban luar, oli, kampas rem) dibagi secara merata ke plat nomor yang berbeda dalam jenis motor yang sama, sekaligus menyeimbangkan total tagihan Rupiah antar motor.
- **Validasi Angka Otomatis**: Memeriksa apakah jumlah barang per termin cocok dengan total RAB, mendeteksi plat nomor ganda (ditandai warna oranye), dan mencegah kesalahan hitung sebelum file Excel diunduh.
- **Bisa Ditunda & Dilanjutkan Antar Termin**: Semua pekerjaan tersimpan otomatis di komputer Anda. Jika saat ini baru **Termin 1** yang siap dan **Termin 2** masih kosong, Anda cukup kerjakan Termin 1 lalu kunci (*Lock*). Bulan depan saat Termin 2 sudah terisi di file RAB, cukup unggah ulang file RAB terbaru pada project yang sama — data Termin 1 tetap aman terkunci dan Termin 2 otomatis melanjutkan ke plat yang belum kebagian.
- **Fleksibel & Bisa Diubah Manual**: Anda bisa memberi nama project sendiri, mengubah kop perusahaan/klien, mengatur kode singkatan (*Prefix*) untuk nomor invoice, menggabungkan beberapa varian tipe motor ke dalam 1 grup RAB (dengan persetujuan Anda), hingga memindahkan barang tertentu secara manual antar plat motor.
- **Hasil Excel Rapi & Siap Cetak**:
  - **Sheet 1 (`Rekap Invoice`)**: Daftar seluruh plat kendaraan dalam satu tabel lengkap dengan **Grand Total** serta ringkasan per tipe motor di bagian bawah.
  - **Sheet Berikutnya (`<PREFIX>-<PLAT>`)**: Satu *sheet* untuk satu plat kendaraan (contoh: `NMAX-110066-42`), sudah terhubung langsung dengan rumus Excel.

---

## Persiapan Awal (Hanya Sekali di Awal)

Pastikan komputer Windows Anda sudah terpasang **Python** (disarankan versi 3.10 ke atas).
Jika belum pernah memasang paket pendukung, buka Command Prompt di dalam folder aplikasi ini lalu jalankan satu kali saja:

```bat
pip install -r requirements.txt
```

---

## Cara Menggunakan Aplikasi

### 1. Menjalankan Aplikasi
1. Buka folder aplikasi ini di komputer Anda.
2. **Klik dua kali file `run.bat`**.
3. Jendela hitam kecil akan muncul (biarkan tetap terbuka selama Anda bekerja), dan browser akan otomatis membuka alamat **`http://localhost:8000`**.

### 2. Membuat Project Baru
1. Klik tombol **`+ Buat Project Baru`** di sebelah kiri.
2. Ketik nama project agar mudah dilacak (contoh: *Servis Armada R2 2026 - Tahap 1*), lalu klik **Buat Project**.
   - Nama project juga bisa diubah kapan saja lewat ikon pensil (**✎**) di daftar sebelah kiri atau di bagian atas layar.

### 3. Mengunggah File & Mengatur Kop Invoice (Tab 1)
1. **Unggah File RAB (`.xlsx`)**: Pilih file RAB Anda lalu klik **Proses / Update File RAB**.
2. **Unggah Daftar Kendaraan**: Pilih file Excel/CSV yang berisi 2 kolom (**Merk/Tipe Motor** dan **Plat Nomor**), atau salin-tempel (*copy-paste*) langsung di kotak yang tersedia.
   - Contoh referensi file tersedia di folder **`template_docs/`**.
3. **Atur Header & Klien (Dilengkapi Live Preview)**:
   - Kolom identitas perusahaan pengirim (**Nama Perusahaan**, **Alamat Perusahaan**, **Nama Penandatangan**, misal `CV. XXX`) serta tujuan penagihan (**`Kepada Yth`** dan **`Alamat`**) dibiarkan **kosong secara bawaan** agar Anda bebas mengisinya sesuai identitas perusahaan dan klien masing-masing.
   - Setiap ketikan pada kolom tersebut langsung terlihat di panel **Preview Tampilan Dokumen** di sebelah kanan, lalu klik **Simpan Pengaturan Dokumen**.

### 4. Validasi, Mapping Motor & Prefix (Tab 2)
1. Periksa kotak laporan validasi di bagian paling atas.
2. **Cek Status Termin**: Aplikasi otomatis mengenali termin mana yang sudah **Ready** dan mana yang masih **Kosong**.
3. **Mapping Grup Motor & Prefix**:
   - Pastikan setiap grup motor di RAB sudah tercentang ke tipe motor yang sesuai di Daftar Kendaraan.
   - Jika 1 grup di RAB mencakup lebih dari 1 tipe motor berbeda (misal `BMW 850` berisi `BMW F850 GS` dan `BMW R850 GS`), centang keduanya lalu centang **`Setujui / Validasi User`**.
   - Ubah kode singkatan **Prefix** sesuai keinginan (contoh: `NMAX`, `HYT`, `VXN`, `KWSK150`) — aplikasi akan mengingat singkatan ini untuk project berikutnya.
   - Klik **Simpan Mapping & Prefix**.
4. **Cek Plat Ganda**: Jika ada nomor plat yang tertulis ganda, barisnya akan berwarna **oranye** pada tabel *Daftar Unit & Koreksi Typo Nomor Plat*. Perbaiki nomor platnya lalu klik **Simpan** hingga warnanya kembali normal.
5. **Cari & Pindah Item dari Tabel RAB**: Pada tabel *Rincian Pembacaan Item RAB*, Anda bisa mencari nama barang atau merk motor, klik **`Pindah Plat`** untuk memindahkan barang tertentu secara manual antar plat motor, atau klik **`Koreksi`** bila ada salah ketik angka di RAB.

### 5. Preview Invoice & Pengaturan Tanggal per Termin (Tab 3)
1. Pilih **Termin** yang ingin dikerjakan.
2. Isi **Judul Rekap**, pilih format tanggal (**`mm-yyyy`** sebagai bawaan atau **`dd-mm-yyyy`**), dan masukkan **Tanggal Invoice** cukup **1 kali** untuk seluruh plat di termin tersebut, lalu klik **Simpan Pengaturan Termin**.
3. Klik salah satu nomor plat di daftar sebelah kiri untuk melihat tampilan lembar invoice-nya di sebelah kanan. Anda juga bisa memindahkan atau menukar silang barang antar plat langsung dari lembar preview.
4. Jika pembagian Termin 1 sudah final, klik **`Kunci Termin Ini`** agar tidak berubah saat nanti Anda mengunggah pembaruan RAB untuk Termin 2.

### 6. Mengunduh File Excel (Tab 4)
1. Pilih **Termin** yang akan dicetak.
2. Secara bawaan seluruh tipe motor digabung dalam 1 file Excel (atau Anda dapat menghapus centang tipe motor tertentu jika ingin mengunduh sebagian saja).
3. Klik **`Download File Excel (.xlsx)`**. File siap dibuka di Microsoft Excel dan langsung dicetak.

---

## Catatan untuk Developer (Pengembangan Lanjut)

Bagian ini ditujukan bagi pengembang yang ingin memodifikasi atau memperluas aplikasi:

- **Tech Stack**: Python 3.10+, FastAPI, Uvicorn, OpenPyXL, SQLite (`sqlite3` bawaan Python), dan frontend Vanilla HTML/CSS/JS tanpa dependensi CDN eksternal (*offline-first*).
- **Struktur Proyek**:
  - `app.py` — Entry point FastAPI, REST API endpoints, dan serving file statis.
  - `core/database.py` — Skema SQLite (`projects`, `rab_groups`, `rab_items`, `vehicles`, `allocations`, `prefix_memory`) dengan auto-migrasi kolom.
  - `core/rab_parser.py` — Parser Excel RAB multi-header & multi-termin dengan fallback evaluator rumus sederhana.
  - `core/vehicle_parser.py` — Parser daftar kendaraan (`.xlsx`/`.csv`/teks), *fuzzy multi-type matcher*, dan generator prefix.
  - `core/validator.py` — Mesin validasi kuota RAB, harga, duplikasi plat, serta mekanisme *human-in-the-loop approval*.
  - `core/distributor.py` — Algoritma distribusi bilangan bulat adil lintas termin & *Rupiah load-balancing*.
  - `core/project_service.py` — Orkestrasi siklus hidup project, penguncian termin, dan transfer/tukar item terkunci kuota.
  - `core/excel_exporter.py` — Generator workbook `.xlsx` menggunakan rumus Excel langsung (`SUM`, `COUNTIF`, `SUMIF`, referensi antar-sheet).
  - `static/` — Antarmuka web SPA (`index.html`, `styles.css`, `app.js`).
- **Menjalankan Mode Development**:
  ```bash
  pip install -r requirements.txt
  uvicorn app:app --reload --host 127.0.0.1 --port 8000
  ```
- **Data Lokal**: Database SQLite dibuat otomatis di `data/invoice_app.db` (diabaikan oleh `.gitignore`).
