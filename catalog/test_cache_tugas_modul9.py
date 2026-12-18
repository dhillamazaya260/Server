"""Tugas Modul 9: caching Lesson & Assignment per Course.

Mencakup 8 skenario pengujian tugas:
1 MISS, 2 HIT, 3 key + TTL, 4 invalidation (tambah/ubah/hapus, pindah Course,
Course dihapus), 5 tanpa token 401, 6 tanpa hak akses 403 walau cache ada,
7 keanggotaan dicabut 403, 8 seluruh test lulus.
"""
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from catalog.cache_utils import (
    course_assignments_key,
    course_lessons_key,
)
from catalog.models import Assignment, Course, Enrollment, Lesson
from catalog.testutils import APIMixin


class LessonCacheTest(APIMixin, TestCase):
    def setUp(self):
        cache.clear()
        self.admin = self.make_user("l_adm", "ADMIN")
        self.owner = self.make_user("l_owner", "LECTURER")
        self.other = self.make_user("l_other", "LECTURER")
        self.member = self.make_user("l_member", "STUDENT")
        self.outsider = self.make_user("l_outsider", "STUDENT")
        self.course = Course.objects.create(
            code="LC1", title="Lesson Cache", lecturer=self.owner)
        Enrollment.objects.create(student=self.member, course=self.course)
        Lesson.objects.create(course=self.course, title="L1", content="x", order=1)
        self.url = f"/api/courses/{self.course.pk}/lessons"
        self.key = course_lessons_key(self.course.pk)

    def _queries(self, user):
        with CaptureQueriesContext(connection) as ctx:
            r = self.call("get", self.url, user)
        self.assertEqual(r.status_code, 200)
        return len(ctx), r

    # 1 + 2
    def test_miss_then_hit_uses_fewer_queries(self):
        self.assertIsNone(cache.get(self.key))
        miss, r1 = self._queries(self.owner)
        self.assertIsNotNone(cache.get(self.key))
        hit, r2 = self._queries(self.owner)
        self.assertLess(hit, miss)           # query daftar Lesson dilewati
        self.assertEqual(r1.json(), r2.json())

    # 3
    def test_key_and_ttl(self):
        self.call("get", self.url, self.owner)
        self.assertTrue(cache.has_key(self.key))
        ttl = cache.ttl(self.key)
        self.assertTrue(290 <= ttl <= 300, ttl)

    # 5
    def test_no_token_401(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

    # 6
    def test_no_access_403_even_if_cached(self):
        self.call("get", self.url, self.owner)                 # bentuk cache
        self.assertTrue(cache.has_key(self.key))
        self.assertEqual(self.call("get", self.url, self.outsider).status_code, 403)
        self.assertEqual(self.call("get", self.url, self.other).status_code, 403)

    # 7
    def test_membership_revoked_403_even_if_cached(self):
        self.assertEqual(self.call("get", self.url, self.member).status_code, 200)
        Enrollment.objects.filter(student=self.member).delete()
        self.assertTrue(cache.has_key(self.key))
        self.assertEqual(self.call("get", self.url, self.member).status_code, 403)

    def test_404_for_unknown_course(self):
        r = self.call("get", "/api/courses/99999999/lessons", self.admin)
        self.assertEqual(r.status_code, 404)

    # 4
    def test_create_patch_delete_invalidate(self):
        def warm():
            self.call("get", self.url, self.owner)
            self.assertTrue(cache.has_key(self.key))

        warm()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("post", "/api/lessons", self.owner, {
                "course_id": self.course.pk, "title": "L2", "order": 2})
        self.assertEqual(r.status_code, 201)
        self.assertFalse(cache.has_key(self.key))
        data = self.call("get", self.url, self.owner).json()
        self.assertEqual([x["title"] for x in data["lessons"]], ["L1", "L2"])

        lesson_id = r.json()["id"]
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("patch", f"/api/lessons/{lesson_id}", self.owner,
                          {"title": "L2 revisi"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(cache.has_key(self.key))
        data = self.call("get", self.url, self.owner).json()
        self.assertIn("L2 revisi", [x["title"] for x in data["lessons"]])

        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("delete", f"/api/lessons/{lesson_id}", self.owner)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(cache.has_key(self.key))
        data = self.call("get", self.url, self.owner).json()
        self.assertEqual(len(data["lessons"]), 1)

    def test_move_lesson_invalidates_source_and_target(self):
        c2 = Course.objects.create(code="LC2", title="Tujuan", lecturer=self.owner)
        url2 = f"/api/courses/{c2.pk}/lessons"
        key2 = course_lessons_key(c2.pk)
        self.call("get", self.url, self.owner)
        self.call("get", url2, self.owner)
        self.assertTrue(cache.has_key(self.key) and cache.has_key(key2))
        lesson = Lesson.objects.get(course=self.course)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("patch", f"/api/lessons/{lesson.pk}", self.owner,
                          {"course_id": c2.pk})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(cache.has_key(self.key))
        self.assertFalse(cache.has_key(key2))
        self.assertEqual(len(self.call("get", url2, self.owner).json()["lessons"]), 1)
        self.assertEqual(len(self.call("get", self.url, self.owner).json()["lessons"]), 0)

    def test_course_delete_invalidates(self):
        self.call("get", self.url, self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("delete", f"/api/courses/{self.course.pk}", self.owner)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(cache.has_key(self.key))
        self.assertEqual(self.call("get", self.url, self.admin).status_code, 404)

    def test_course_code_change_invalidates(self):
        self.call("get", self.url, self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("patch", f"/api/courses/{self.course.pk}", self.owner,
                          {"code": "LCNEW"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(cache.has_key(self.key))
        self.assertEqual(
            self.call("get", self.url, self.owner).json()["course_code"], "LCNEW")


class AssignmentCacheTest(APIMixin, TestCase):
    def setUp(self):
        cache.clear()
        self.owner = self.make_user("a_owner", "LECTURER")
        self.other = self.make_user("a_other", "LECTURER")
        self.member = self.make_user("a_member", "STUDENT")
        self.outsider = self.make_user("a_outsider", "STUDENT")
        self.course = Course.objects.create(
            code="AC1", title="Assignment Cache", lecturer=self.owner)
        Enrollment.objects.create(student=self.member, course=self.course)
        Assignment.objects.create(
            course=self.course, title="T1", deadline=timezone.now())
        self.url = f"/api/courses/{self.course.pk}/assignments"
        self.key = course_assignments_key(self.course.pk)

    def _queries(self, user):
        with CaptureQueriesContext(connection) as ctx:
            r = self.call("get", self.url, user)
        self.assertEqual(r.status_code, 200)
        return len(ctx), r

    def test_miss_then_hit(self):
        self.assertIsNone(cache.get(self.key))
        miss, r1 = self._queries(self.member)
        hit, r2 = self._queries(self.member)
        self.assertLess(hit, miss)
        self.assertEqual(r1.json(), r2.json())

    def test_key_and_ttl_120(self):
        self.call("get", self.url, self.owner)
        ttl = cache.ttl(self.key)
        self.assertTrue(110 <= ttl <= 120, ttl)

    def test_no_token_401(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_no_access_403_even_if_cached(self):
        self.call("get", self.url, self.member)
        self.assertTrue(cache.has_key(self.key))
        self.assertEqual(self.call("get", self.url, self.outsider).status_code, 403)
        self.assertEqual(self.call("get", self.url, self.other).status_code, 403)

    def test_membership_revoked_403_even_if_cached(self):
        self.assertEqual(self.call("get", self.url, self.member).status_code, 200)
        Enrollment.objects.filter(student=self.member).delete()
        self.assertEqual(self.call("get", self.url, self.member).status_code, 403)

    def test_create_patch_delete_invalidate(self):
        self.call("get", self.url, self.owner)
        body = {"course_id": self.course.pk, "title": "T2",
                "deadline": "2030-01-01T10:00:00Z"}
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("post", "/api/assignments", self.owner, body)
        self.assertEqual(r.status_code, 201)
        self.assertFalse(cache.has_key(self.key))
        self.assertEqual(len(self.call("get", self.url, self.owner).json()["assignments"]), 2)

        aid = r.json()["id"]
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("patch", f"/api/assignments/{aid}", self.owner,
                          {"title": "T2 revisi"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(cache.has_key(self.key))
        titles = [a["title"] for a in
                  self.call("get", self.url, self.owner).json()["assignments"]]
        self.assertIn("T2 revisi", titles)

        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("delete", f"/api/assignments/{aid}", self.owner)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(cache.has_key(self.key))
        self.assertEqual(len(self.call("get", self.url, self.owner).json()["assignments"]), 1)

    def test_move_assignment_invalidates_source_and_target(self):
        c2 = Course.objects.create(code="AC2", title="Tujuan", lecturer=self.owner)
        url2 = f"/api/courses/{c2.pk}/assignments"
        key2 = course_assignments_key(c2.pk)
        self.call("get", self.url, self.owner)
        self.call("get", url2, self.owner)
        a = Assignment.objects.get(course=self.course)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call("patch", f"/api/assignments/{a.pk}", self.owner,
                          {"course_id": c2.pk})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(cache.has_key(self.key))
        self.assertFalse(cache.has_key(key2))

    def test_course_delete_invalidates(self):
        self.call("get", self.url, self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            self.call("delete", f"/api/courses/{self.course.pk}", self.owner)
        self.assertFalse(cache.has_key(self.key))
        self.assertEqual(self.call("get", self.url, self.owner).status_code, 404)