"""Modul 8: JWT + RBAC + Ownership + Membership pada 4 fitur."""
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from catalog.models import Assignment, Course, Enrollment, Lesson, Submission
from catalog.testutils import APIMixin


class Modul8SecurityTest(APIMixin, TestCase):
    def setUp(self):
        cache.clear()
        self.admin = self.make_user("adm8", "ADMIN")
        self.a = self.make_user("dosen_a", "LECTURER")
        self.b = self.make_user("dosen_b", "LECTURER")
        self.s1 = self.make_user("student_a", "STUDENT")
        self.s2 = self.make_user("student_b", "STUDENT")
        self.course = Course.objects.create(
            code="M8", title="Modul 8", lecturer=self.a)
        Enrollment.objects.create(student=self.s1, course=self.course)
        self.lesson = Lesson.objects.create(
            course=self.course, title="Lesson", content="Materi", order=1)
        self.task = Assignment.objects.create(
            course=self.course, title="Tugas", deadline=timezone.now())
        self.sub = Submission.objects.create(
            assignment=self.task, student=self.s1, content="Jawaban")

    # ---- 4 test dari modul
    def test_enroll_other(self):
        r = self.call("post", "/api/enrollments", self.s1, {
            "student_id": self.s2.pk, "course_id": self.course.pk})
        self.assertEqual(r.status_code, 403)

    def test_lesson_nonmember(self):
        r = self.call("get", f"/api/lessons/{self.lesson.pk}", self.s2)
        self.assertEqual(r.status_code, 403)

    def test_assignment_other_lecturer(self):
        r = self.call("patch", f"/api/assignments/{self.task.pk}", self.b,
                      {"title": "Baru"})
        self.assertEqual(r.status_code, 403)

    def test_student_cannot_grade(self):
        r = self.call("patch", f"/api/submissions/{self.sub.pk}", self.s1,
                      {"grade": 90})
        self.assertEqual(r.status_code, 403)
        self.sub.refresh_from_db()
        self.assertIsNone(self.sub.grade)

    # ---- Enrollment
    def test_enroll_self_201_then_duplicate_409(self):
        c2 = Course.objects.create(code="M8B", title="B", lecturer=self.a)
        body = {"student_id": self.s2.pk, "course_id": c2.pk}
        self.assertEqual(self.call("post", "/api/enrollments", self.s2, body).status_code, 201)
        self.assertEqual(self.call("post", "/api/enrollments", self.s2, body).status_code, 409)

    def test_student_list_enrollment_only_own(self):
        Enrollment.objects.create(student=self.s2, course=self.course)
        r = self.call("get", "/api/enrollments", self.s1)
        self.assertEqual({e["student_id"] for e in r.json()}, {self.s1.pk})

    def test_student_delete_enrollment_403_admin_204(self):
        e = Enrollment.objects.get(student=self.s1)
        self.assertEqual(self.call("delete", f"/api/enrollments/{e.pk}", self.s1).status_code, 403)
        self.assertEqual(self.call("delete", f"/api/enrollments/{e.pk}", self.admin).status_code, 204)

    # ---- Lesson
    def test_lesson_member_200_and_no_token_401(self):
        self.assertEqual(self.call("get", f"/api/lessons/{self.lesson.pk}", self.s1).status_code, 200)
        self.assertEqual(self.client.get(f"/api/lessons/{self.lesson.pk}").status_code, 401)

    def test_student_create_lesson_403_owner_201(self):
        body = {"course_id": self.course.pk, "title": "N", "order": 2}
        self.assertEqual(self.call("post", "/api/lessons", self.s1, body).status_code, 403)
        self.assertEqual(self.call("post", "/api/lessons", self.a, body).status_code, 201)

    def test_move_lesson_to_other_lecturer_course_403(self):
        c2 = Course.objects.create(code="M8C", title="C", lecturer=self.b)
        r = self.call("patch", f"/api/lessons/{self.lesson.pk}", self.a,
                      {"course_id": c2.pk})
        self.assertEqual(r.status_code, 403)

    # ---- Assignment
    def test_assignment_member_200_nonmember_403_student_create_403(self):
        self.assertEqual(self.call("get", f"/api/assignments/{self.task.pk}", self.s1).status_code, 200)
        self.assertEqual(self.call("get", f"/api/assignments/{self.task.pk}", self.s2).status_code, 403)
        body = {"course_id": self.course.pk, "title": "T",
                "deadline": "2030-01-01T10:00:00Z"}
        self.assertEqual(self.call("post", "/api/assignments", self.s1, body).status_code, 403)
        self.assertEqual(self.call("post", "/api/assignments", self.a, body).status_code, 201)

    def test_move_assignment_with_submission_409(self):
        c2 = Course.objects.create(code="M8D", title="D", lecturer=self.a)
        r = self.call("patch", f"/api/assignments/{self.task.pk}", self.a,
                      {"course_id": c2.pk})
        self.assertEqual(r.status_code, 409)

    # ---- Submission
    def test_submission_flow(self):
        t2 = Assignment.objects.create(
            course=self.course, title="T2", deadline=timezone.now())
        r = self.call("post", "/api/submissions", self.s1, {
            "assignment_id": t2.pk, "student_id": self.s1.pk, "content": "A"})
        self.assertEqual(r.status_code, 201)            # D01
        sid = r.json()["id"]
        r = self.call("patch", f"/api/submissions/{sid}", self.s1, {"content": "Revisi"})
        self.assertEqual(r.status_code, 200)            # D06
        r = self.call("patch", f"/api/submissions/{sid}", self.a, {"grade": 90})
        self.assertEqual(r.status_code, 200)            # D07
        r = self.call("patch", f"/api/submissions/{sid}", self.s1, {"content": "Lagi"})
        self.assertEqual(r.status_code, 403)            # D10

    def test_student_post_with_grade_403(self):
        t2 = Assignment.objects.create(
            course=self.course, title="T2", deadline=timezone.now())
        r = self.call("post", "/api/submissions", self.s1, {
            "assignment_id": t2.pk, "student_id": self.s1.pk, "grade": 0})
        self.assertEqual(r.status_code, 403)            # D02

    def test_student_post_for_other_403_and_nonmember_403(self):
        body = {"assignment_id": self.task.pk, "student_id": self.s1.pk}
        self.assertEqual(self.call("post", "/api/submissions", self.s2, body).status_code, 403)  # D03
        body = {"assignment_id": self.task.pk, "student_id": self.s2.pk}
        self.assertEqual(self.call("post", "/api/submissions", self.s2, body).status_code, 403)  # D04

    def test_student_read_other_submission_403_and_no_token_401(self):
        self.assertEqual(self.call("get", f"/api/submissions/{self.sub.pk}", self.s2).status_code, 403)  # D05
        self.assertEqual(self.client.get(f"/api/submissions/{self.sub.pk}").status_code, 401)           # D14

    def test_lecturer_cannot_edit_content_or_other_lecturer_grade(self):
        url = f"/api/submissions/{self.sub.pk}"
        self.assertEqual(self.call("patch", url, self.a, {"content": "x"}).status_code, 403)  # D08
        self.assertEqual(self.call("patch", url, self.b, {"grade": 80}).status_code, 403)     # D09

    def test_grade_out_of_range_400_and_student_delete_403_admin_204(self):
        url = f"/api/submissions/{self.sub.pk}"
        self.assertEqual(self.call("patch", url, self.a, {"grade": 101}).status_code, 400)  # D13
        self.assertEqual(self.call("delete", url, self.s1).status_code, 403)                # D11
        self.assertEqual(self.call("delete", url, self.admin).status_code, 204)             # D12

    def test_lecturer_can_grade_after_student_unenrolled(self):
        Enrollment.objects.filter(student=self.s1).delete()
        r = self.call("patch", f"/api/submissions/{self.sub.pk}", self.a, {"grade": 75})
        self.assertEqual(r.status_code, 200)