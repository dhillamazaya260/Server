"""Modul 6 + Modul 7: API Course, JWT, RBAC, Ownership."""
from django.core.cache import cache
from django.test import TestCase

from catalog.models import Course
from catalog.testutils import APIMixin
from users.models import User
from users.security import create_access_token


class CourseAPITest(APIMixin, TestCase):
    def setUp(self):
        cache.clear()  # cache khusus test (Redis DB 15)
        self.lecturer = User.objects.create_user(
            username="api_lecturer", password="test12345", role="LECTURER"
        )
        self.course = Course.objects.create(
            code="API_TEST", title="Course API Test", lecturer=self.lecturer
        )
        self.token = create_access_token(self.lecturer)
        self.auth_header = f"Bearer {self.token}"

    def test_list_courses(self):
        response = self.client.get("/api/courses?limit=5")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(r["code"] == "API_TEST" for r in response.json()))

    def test_detail_course(self):
        response = self.client.get(f"/api/courses/{self.course.id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], "API_TEST")

    def test_course_not_found(self):
        response = self.client.get("/api/courses/99999999")
        self.assertEqual(response.status_code, 404)

    def test_put_course(self):
        response = self.client.put(
            f"/api/courses/{self.course.id}",
            data={
                "code": "API_UPDATED",
                "title": "Course Diperbarui",
                "lecturer_id": self.lecturer.id,
                "description": "Update dengan PUT",
                "is_active": True,
            },
            content_type="application/json",
            HTTP_AUTHORIZATION=self.auth_header,
        )
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Course Diperbarui")

    def test_patch_course(self):
        response = self.client.patch(
            f"/api/courses/{self.course.id}",
            data={"title": "Judul Baru"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.auth_header,
        )
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Judul Baru")
        self.assertEqual(self.course.code, "API_TEST")

    def test_delete_course(self):
        response = self.client.delete(
            f"/api/courses/{self.course.id}",
            HTTP_AUTHORIZATION=self.auth_header,
        )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Course.objects.filter(id=self.course.id).exists())


class CourseSecurityTest(APIMixin, TestCase):
    """Empat skenario tambahan Modul 7 + autentikasi dasar."""

    def setUp(self):
        cache.clear()
        self.admin = self.make_user("adm", "ADMIN")
        self.a = self.make_user("dosen_a", "LECTURER")
        self.b = self.make_user("dosen_b", "LECTURER")
        self.student = self.make_user("mhs", "STUDENT")
        self.course = Course.objects.create(
            code="SEC01", title="Keamanan", lecturer=self.a
        )
        self.url = f"/api/courses/{self.course.pk}"

    # --- 4 skenario wajib Modul 7
    def test_update_without_token_401(self):
        r = self.call("patch", self.url, data={"title": "X"})
        self.assertEqual(r.status_code, 401)

    def test_student_create_course_403(self):
        r = self.call("post", "/api/courses", self.student, {
            "code": "S1", "title": "T", "lecturer_id": self.a.pk})
        self.assertEqual(r.status_code, 403)

    def test_other_lecturer_update_403(self):
        r = self.call("patch", self.url, self.b, {"title": "X"})
        self.assertEqual(r.status_code, 403)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Keamanan")

    def test_move_ownership_403(self):
        r = self.call("patch", self.url, self.a, {"lecturer_id": self.b.pk})
        self.assertEqual(r.status_code, 403)
        self.course.refresh_from_db()
        self.assertEqual(self.course.lecturer_id, self.a.pk)

    # --- tambahan
    def test_lecturer_create_for_other_403(self):
        r = self.call("post", "/api/courses", self.a, {
            "code": "S2", "title": "T", "lecturer_id": self.b.pk})
        self.assertEqual(r.status_code, 403)

    def test_lecturer_create_own_201_and_admin_201(self):
        r = self.call("post", "/api/courses", self.a, {
            "code": "S3", "title": "T", "lecturer_id": self.a.pk})
        self.assertEqual(r.status_code, 201)
        r = self.call("post", "/api/courses", self.admin, {
            "code": "S4", "title": "T", "lecturer_id": self.b.pk})
        self.assertEqual(r.status_code, 201)

    def test_duplicate_code_400(self):
        r = self.call("post", "/api/courses", self.a, {
            "code": "SEC01", "title": "T", "lecturer_id": self.a.pk})
        self.assertEqual(r.status_code, 400)

    def test_admin_can_patch_and_delete(self):
        r = self.call("patch", self.url, self.admin, {"title": "Admin"})
        self.assertEqual(r.status_code, 200)
        r = self.call("delete", self.url, self.admin)
        self.assertEqual(r.status_code, 204)

    def test_student_delete_403(self):
        r = self.call("delete", self.url, self.student)
        self.assertEqual(r.status_code, 403)

    def test_login_ok_and_wrong_password(self):
        r = self.call("post", "/api/auth/login", data={
            "username": "dosen_a", "password": self.PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertIn("access_token", r.json())
        r = self.call("post", "/api/auth/login", data={
            "username": "dosen_a", "password": "salah"})
        self.assertEqual(r.status_code, 401)

    def test_me_valid_missing_and_tampered_token(self):
        r = self.call("get", "/api/auth/me", self.a)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["role"], "LECTURER")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        bad = self.client.get(
            "/api/auth/me", HTTP_AUTHORIZATION="Bearer abc.def.ghi")
        self.assertEqual(bad.status_code, 401)