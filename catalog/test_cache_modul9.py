"""Modul 9 LAB I: 5 test dasar caching Course (cache-aside + invalidation)."""
from django.core.cache import cache
from django.test import TestCase

from catalog.models import Course
from users.models import User
from users.security import create_access_token


class CacheWeek9Test(TestCase):
    def setUp(self):
        self.lecturer = User.objects.create_user(
            username="cache_owner", password="test12345", role="LECTURER"
        )
        self.other = User.objects.create_user(
            username="cache_other", password="test12345", role="LECTURER"
        )
        self.course = Course.objects.create(
            code="CACHE_TEST", title="Judul Lama", lecturer=self.lecturer
        )
        self.url = f"/api/courses/{self.course.pk}"
        self.key = f"course:detail:{self.course.pk}"
        self.keys = [self.key, "week9:test:crud"] + [
            f"courses:list:limit:{n}" for n in range(1, 101)
        ]
        cache.delete_many(self.keys)
        self.addCleanup(cache.delete_many, self.keys)

    def auth(self, user):
        return {"HTTP_AUTHORIZATION": "Bearer " + create_access_token(user)}

    def test_set_get_delete(self):
        cache.set("week9:test:crud", {"ok": True}, timeout=60)
        self.assertEqual(cache.get("week9:test:crud"), {"ok": True})
        cache.delete("week9:test:crud")
        self.assertIsNone(cache.get("week9:test:crud"))

    def test_detail_miss_hit(self):
        self.assertIsNone(cache.get(self.key))
        with self.assertNumQueries(1):
            r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(cache.get(self.key), r.json())
        with self.assertNumQueries(0):
            r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    def test_patch_invalidation(self):
        self.client.get(self.url)
        for n in (5, 10):
            self.client.get(f"/api/courses?limit={n}")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.patch(
                self.url,
                data={"title": "Judul Baru"},
                content_type="application/json",
                **self.auth(self.lecturer),
            )
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(cache.get(self.key))
        for n in (5, 10):
            self.assertIsNone(cache.get(f"courses:list:limit:{n}"))
        self.assertEqual(self.client.get(self.url).json()["title"], "Judul Baru")

    def test_other_lecturer_forbidden(self):
        self.client.get(self.url)
        r = self.client.patch(
            self.url,
            data={"title": "Ditolak"},
            content_type="application/json",
            **self.auth(self.other),
        )
        self.assertEqual(r.status_code, 403)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Judul Lama")

    def test_delete_invalidation(self):
        self.client.get(self.url)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete(self.url, **self.auth(self.lecturer))
        self.assertEqual(r.status_code, 204)
        self.assertIsNone(cache.get(self.key))
        self.assertEqual(self.client.get(self.url).status_code, 404)