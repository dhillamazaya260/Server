"""Tugas Modul 6: 6 test Lesson & Enrollment (disesuaikan dengan JWT Modul 7-8)."""
from django.core.cache import cache
from django.test import TestCase

from catalog.models import Course, Enrollment, Lesson
from catalog.testutils import APIMixin


class LessonEnrollmentTaskTest(APIMixin, TestCase):
    def setUp(self):
        cache.clear()
        self.lecturer = self.make_user("t6_dosen", "LECTURER")
        self.student = self.make_user("t6_mhs", "STUDENT")
        self.course = Course.objects.create(
            code="T6", title="Tugas 6", lecturer=self.lecturer
        )

    def test_1_create_lesson(self):
        r = self.call("post", "/api/lessons", self.lecturer, {
            "course_id": self.course.pk, "title": "L1", "order": 1})
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Lesson.objects.filter(title="L1").exists())

    def test_2_update_lesson(self):
        lesson = Lesson.objects.create(
            course=self.course, title="Lama", content="x", order=1)
        r = self.call("patch", f"/api/lessons/{lesson.pk}", self.lecturer,
                      {"title": "Baru"})
        self.assertEqual(r.status_code, 200)
        lesson.refresh_from_db()
        self.assertEqual(lesson.title, "Baru")

    def test_3_delete_lesson(self):
        lesson = Lesson.objects.create(
            course=self.course, title="Hapus", content="x", order=1)
        r = self.call("delete", f"/api/lessons/{lesson.pk}", self.lecturer)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Lesson.objects.filter(pk=lesson.pk).exists())

    def test_4_create_lesson_course_not_found(self):
        r = self.call("post", "/api/lessons", self.lecturer, {
            "course_id": 99999999, "title": "L", "order": 1})
        self.assertEqual(r.status_code, 404)

    def test_5_enroll_student(self):
        r = self.call("post", "/api/enrollments", self.student, {
            "student_id": self.student.pk, "course_id": self.course.pk})
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Enrollment.objects.filter(
            student=self.student, course=self.course).exists())

    def test_6_enroll_twice_conflict(self):
        Enrollment.objects.create(student=self.student, course=self.course)
        r = self.call("post", "/api/enrollments", self.student, {
            "student_id": self.student.pk, "course_id": self.course.pk})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Enrollment.objects.filter(
            student=self.student, course=self.course).count(), 1)

    def test_extra_duplicate_lesson_order_400(self):
        Lesson.objects.create(course=self.course, title="A", content="x", order=1)
        r = self.call("post", "/api/lessons", self.lecturer, {
            "course_id": self.course.pk, "title": "B", "order": 1})
        self.assertEqual(r.status_code, 400)

    def test_extra_lecturer_cannot_enroll_student(self):
        r = self.call("post", "/api/enrollments", self.lecturer, {
            "student_id": self.student.pk, "course_id": self.course.pk})
        self.assertEqual(r.status_code, 403)