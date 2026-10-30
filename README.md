# Simple LMS — Minggu 4 & 5 (Django + PostgreSQL + Docker)

Core LMS Models (User, Course, Lesson, Enrollment, Assignment, Submission) dan eksperimen optimasi database.

## Menjalankan dari nol
```bash
cp .env.example .env            # lalu sesuaikan isinya
docker compose build
docker compose up -d
docker compose exec app python manage.py makemigrations
docker compose exec app python manage.py migrate
docker compose exec app python manage.py seed_demo
```
Admin: http://localhost:8000/admin/ (user `admin`, dibuat oleh `seed_demo` — hanya untuk development).

## Test
```bash
docker compose exec app python manage.py test catalog
```

## Dataset performa (Minggu 5)
```bash
docker compose exec app python manage.py generate_performance_data
docker compose exec app python manage.py generate_relationship_data
```

## Mengulang benchmark
```bash
docker compose exec app python manage.py benchmark_queries
```

## Hasil pengujian
Isi dari output `benchmark_queries` milik sendiri.

| Percobaan | Query BEFORE | Query AFTER | Kesimpulan |
|---|---|---|---|
| Course + Lecturer (select_related) | | | |
| Course + Lesson (prefetch_related) | | | |
| Database Index | EXPLAIN sebelum | EXPLAIN sesudah | |
