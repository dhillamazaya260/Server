"""Helper cache Redis untuk Simple LMS (Modul 9).

Semua key dan TTL dikumpulkan di sini supaya api.py dan test memakai
nilai yang sama. Penghapusan cache dilakukan lewat transaction.on_commit
agar baru terjadi setelah perubahan di PostgreSQL benar-benar commit.
"""
from django.core.cache import cache
from django.db import transaction

# TTL (detik)
COURSE_DETAIL_TTL = 300
COURSE_LIST_TTL = 120
COURSE_LESSONS_TTL = 300        # tugas Modul 9: Lesson
COURSE_ASSIGNMENTS_TTL = 120    # tugas Modul 9: Assignment


def course_detail_key(course_id):
    return f"course:detail:{course_id}"


def course_list_key(limit):
    return f"courses:list:limit:{limit}"


def course_lessons_key(course_id):
    return f"course:lessons:{course_id}"


def course_assignments_key(course_id):
    return f"course:assignments:{course_id}"


def _delete_after_commit(keys):
    keys = list(keys)
    transaction.on_commit(lambda: cache.delete_many(keys))


def invalidate_course_cache(course_id):
    """Hapus cache detail Course dan semua variasi list (limit 1-100)."""
    keys = [course_detail_key(course_id)]
    keys += [course_list_key(n) for n in range(1, 101)]
    _delete_after_commit(keys)


def invalidate_lessons_cache(*course_ids):
    """Hapus cache daftar Lesson. Beberapa Course sekaligus (pindah Course)."""
    ids = {cid for cid in course_ids if cid is not None}
    _delete_after_commit(course_lessons_key(cid) for cid in ids)


def invalidate_assignments_cache(*course_ids):
    """Hapus cache daftar Assignment. Beberapa Course sekaligus."""
    ids = {cid for cid in course_ids if cid is not None}
    _delete_after_commit(course_assignments_key(cid) for cid in ids)


def invalidate_course_content_cache(course_id):
    """Hapus cache Lesson + Assignment sebuah Course.

    Dipakai saat Course diubah/dihapus: payload keduanya memuat
    course_code, dan penghapusan Course meng-CASCADE Lesson/Assignment.
    """
    _delete_after_commit(
        [course_lessons_key(course_id), course_assignments_key(course_id)]
    )