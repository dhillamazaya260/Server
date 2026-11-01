# Simple LMS — Django + PostgreSQL + Docker (Minggu 4–5, UTS)

Core LMS Models (User, Course, Lesson, Enrollment, Assignment, Submission) dan eksperimen optimasi database.

## Menjalankan dari nol

Prasyarat: Docker Desktop menyala.

```powershell
copy .env.example .env
docker compose up --build -d
docker compose exec app python manage.py migrate
docker compose exec app python manage.py seed_demo
```

Linux/macOS: ganti `copy` dengan `cp`. Ubah isi `.env` bila perlu (hanya untuk development lokal).

Django Admin: http://localhost:8000/admin/ (user `admin`, password `admin12345`, dibuat oleh `seed_demo`, hanya untuk development).

## Test

```powershell
docker compose exec app python manage.py test catalog
```

## Dataset performa (10.000+ data)

```powershell
docker compose exec app python manage.py generate_performance_data
docker compose exec app python manage.py generate_relationship_data
```

## Mengulang benchmark (N+1 dan EXPLAIN)

```powershell
docker compose exec app python manage.py benchmark_queries
```

## Query Django Shell untuk UTS (Soal 4)

```powershell
docker compose exec app python manage.py shell -c "exec(open('scripts/uts_soal4.py').read())"
```

## Hasil pengujian (rata-rata 3 kali eksekusi)

| Percobaan | Query sebelum | Query sesudah | Waktu sebelum / sesudah |
|---|---|---|---|
| Course + Lecturer (select_related) | 101 | 1 | 0,1232 s / 0,0081 s |
| Course + Lesson (prefetch_related) | 51 | 2 | 0,0890 s / 0,0123 s |
| Index (is_active, title) | Seq Scan, cost 239,06 | Index Scan, cost 8,30 | 2,184 ms / 0,222 ms |
