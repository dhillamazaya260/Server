from datetime import datetime
from decimal import Decimal
from typing import Optional

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError

from catalog.cache_utils import (
    COURSE_ASSIGNMENTS_TTL,
    COURSE_DETAIL_TTL,
    COURSE_LESSONS_TTL,
    COURSE_LIST_TTL,
    course_assignments_key,
    course_detail_key,
    course_lessons_key,
    course_list_key,
    invalidate_assignments_cache,
    invalidate_course_cache,
    invalidate_course_content_cache,
    invalidate_lessons_cache,
)
from catalog.models import (
    Assignment,
    Course,
    Enrollment,
    Lesson,
    Submission,
)
from users.api import router as auth_router
from users.auth import jwt_auth
from users.models import User
from users.permissions import (
    can_grade_submission,
    can_manage_course,
    can_view_course_content,
    can_view_submission,
    require_roles,
)

api = NinjaAPI(title="Simple LMS API", version="1.0")
api.add_router("/auth/", auth_router)


# ===========================================================================
# Modul 6 - Hello
# ===========================================================================
@api.get("/hello")
def hello(request):
    return {"message": "Selamat datang di Simple LMS API"}


# ===========================================================================
# Course (Modul 6 + 7 JWT/RBAC/Ownership + Modul 9 Redis cache)
# ===========================================================================
class CourseOut(Schema):
    id: int
    code: str
    title: str
    is_active: bool
    lecturer_username: str


class CourseIn(Schema):
    code: str
    title: str
    lecturer_id: int
    description: str = ""


class CourseUpdate(Schema):
    code: str
    title: str
    lecturer_id: int
    description: str
    is_active: bool


class CoursePatch(Schema):
    code: Optional[str] = None
    title: Optional[str] = None
    lecturer_id: Optional[int] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


def to_course_out(course):
    return {
        "id": course.id,
        "code": course.code,
        "title": course.title,
        "is_active": course.is_active,
        "lecturer_username": course.lecturer.username,
    }


# Modul 9 LAB F - cache daftar Course (publik, hanya metadata)
@api.get("/courses", response=list[CourseOut])
def list_courses(request, limit: int = 20):
    limit = max(1, min(limit, 100))
    key = course_list_key(limit)
    data = cache.get(key)
    if data is None:
        courses = Course.objects.select_related("lecturer")
        courses = courses.order_by("code")[:limit]
        data = [to_course_out(course) for course in courses]
        cache.set(key, data, timeout=COURSE_LIST_TTL)
    return data


# Modul 9 LAB D - cache detail Course (publik, hanya metadata)
@api.get("/courses/{course_id}", response=CourseOut)
def detail_course(request, course_id: int):
    key = course_detail_key(course_id)
    data = cache.get(key)
    if data is not None:
        return data
    course = get_object_or_404(
        Course.objects.select_related("lecturer"), pk=course_id
    )
    data = to_course_out(course)
    cache.set(key, data, timeout=COURSE_DETAIL_TTL)
    return data


@api.post("/courses", auth=jwt_auth, response={201: CourseOut})
def create_course(request, payload: CourseIn):
    require_roles(request.auth, "ADMIN", "LECTURER")
    if request.auth.role == "LECTURER":
        if payload.lecturer_id != request.auth.pk:
            raise HttpError(403, "Tidak boleh membuat Course untuk dosen lain")
    if not payload.code.strip() or not payload.title.strip():
        raise HttpError(400, "Kode dan judul wajib diisi")
    lecturer = User.objects.filter(
        id=payload.lecturer_id, role="LECTURER"
    ).first()
    if lecturer is None:
        raise HttpError(400, "Lecturer tidak ditemukan")
    try:
        with transaction.atomic():
            course = Course.objects.create(
                code=payload.code.strip(),
                title=payload.title.strip(),
                description=payload.description,
                lecturer=lecturer,
            )
    except IntegrityError:
        raise HttpError(400, "Kode Course sudah digunakan")
    invalidate_course_cache(course.pk)
    return 201, to_course_out(course)


@api.put("/courses/{course_id}", auth=jwt_auth, response=CourseOut)
def update_course(request, course_id: int, payload: CourseUpdate):
    course = get_object_or_404(Course, pk=course_id)
    if not can_manage_course(request.auth, course):
        raise HttpError(403, "Forbidden")
    if not payload.code.strip() or not payload.title.strip():
        raise HttpError(400, "Kode dan judul wajib diisi")
    if request.auth.role == "LECTURER":
        if payload.lecturer_id != request.auth.pk:
            raise HttpError(403, "Tidak boleh mengganti pemilik Course")
    lecturer = User.objects.filter(
        id=payload.lecturer_id, role="LECTURER"
    ).first()
    if lecturer is None:
        raise HttpError(400, "Lecturer tidak ditemukan")
    course.code = payload.code.strip()
    course.title = payload.title.strip()
    course.description = payload.description
    course.lecturer = lecturer
    course.is_active = payload.is_active
    try:
        with transaction.atomic():
            course.save()
    except IntegrityError:
        raise HttpError(400, "Kode Course sudah digunakan")
    invalidate_course_cache(course.pk)
    invalidate_course_content_cache(course.pk)  # payload memuat course_code
    return to_course_out(course)


@api.patch("/courses/{course_id}", auth=jwt_auth, response=CourseOut)
def patch_course(request, course_id: int, payload: CoursePatch):
    course = get_object_or_404(Course, pk=course_id)
    if not can_manage_course(request.auth, course):
        raise HttpError(403, "Forbidden")
    data = payload.dict(exclude_unset=True)
    if not data:
        raise HttpError(400, "Tidak ada data yang diperbarui")
    if any(value is None for value in data.values()):
        raise HttpError(400, "Field tidak boleh null")
    if "code" in data:
        if not data["code"].strip():
            raise HttpError(400, "Kode tidak boleh kosong")
        course.code = data["code"].strip()
    if "title" in data:
        if not data["title"].strip():
            raise HttpError(400, "Judul tidak boleh kosong")
        course.title = data["title"].strip()
    if "description" in data:
        course.description = data["description"]
    if "is_active" in data:
        course.is_active = data["is_active"]
    if "lecturer_id" in data:
        if request.auth.role == "LECTURER":
            if data["lecturer_id"] != request.auth.pk:
                raise HttpError(403, "Tidak boleh mengganti pemilik Course")
        lecturer = User.objects.filter(
            id=data["lecturer_id"], role="LECTURER"
        ).first()
        if lecturer is None:
            raise HttpError(400, "Lecturer tidak ditemukan")
        course.lecturer = lecturer
    try:
        with transaction.atomic():
            course.save()
    except IntegrityError:
        raise HttpError(400, "Kode Course sudah digunakan")
    invalidate_course_cache(course.pk)
    invalidate_course_content_cache(course.pk)
    return to_course_out(course)


@api.delete("/courses/{course_id}", auth=jwt_auth, response={204: None})
def delete_course(request, course_id: int):
    course = get_object_or_404(Course, pk=course_id)
    if not can_manage_course(request.auth, course):
        raise HttpError(403, "Forbidden")
    old_id = course.pk
    course.delete()  # CASCADE: Lesson, Assignment, Enrollment ikut terhapus
    invalidate_course_cache(old_id)
    invalidate_course_content_cache(old_id)
    return 204, None


# ===========================================================================
# Lesson per Course (Modul 8 + cache Modul 9)
# Urutan: autentikasi -> 404 -> izin akses -> BARU baca cache.
# ===========================================================================
@api.get("/courses/{course_id}/lessons", auth=jwt_auth)
def course_lessons(request, course_id: int):
    course = get_object_or_404(Course, pk=course_id)
    if not can_view_course_content(request.auth, course):
        raise HttpError(403, "Forbidden")
    key = course_lessons_key(course_id)
    data = cache.get(key)
    if data is None:
        data = {
            "course_code": course.code,
            "lessons": [
                {"id": lesson.id, "title": lesson.title, "order": lesson.order}
                for lesson in course.lessons.order_by("order")
            ],
        }
        cache.set(key, data, timeout=COURSE_LESSONS_TTL)
    return data


# ===========================================================================
# Assignment per Course (tugas Modul 9)
# ===========================================================================
@api.get("/courses/{course_id}/assignments", auth=jwt_auth)
def course_assignments(request, course_id: int):
    course = get_object_or_404(Course, pk=course_id)
    if not can_view_course_content(request.auth, course):
        raise HttpError(403, "Forbidden")
    key = course_assignments_key(course_id)
    data = cache.get(key)
    if data is None:
        data = {
            "course_code": course.code,
            "assignments": [
                {
                    "id": a.id,
                    "title": a.title,
                    "description": a.description,
                    "deadline": a.deadline.isoformat(),
                }
                for a in course.assignments.order_by("deadline", "id")
            ],
        }
        cache.set(key, data, timeout=COURSE_ASSIGNMENTS_TTL)
    return data


# ===========================================================================
# Enrollment (Modul 8 LAB A)
# ===========================================================================
class EnrollmentOut(Schema):
    id: int
    student_id: int
    student_username: str
    course_id: int
    course_code: str
    enrolled_at: datetime


class EnrollmentIn(Schema):
    student_id: int
    course_id: int


class EnrollmentPatch(Schema):
    student_id: int | None = None
    course_id: int | None = None


def to_enrollment_out(obj):
    return {
        "id": obj.id,
        "student_id": obj.student_id,
        "student_username": obj.student.username,
        "course_id": obj.course_id,
        "course_code": obj.course.code,
        "enrolled_at": obj.enrolled_at,
    }


def get_student(student_id):
    student = User.objects.filter(pk=student_id, role="STUDENT").first()
    if student is None:
        raise HttpError(400, "Student tidak ditemukan")
    return student


def save_enrollment(obj, student_id, course_id):
    student = get_student(student_id)
    course = get_object_or_404(Course, pk=course_id)
    if Enrollment.objects.filter(
        student=student, course=course
    ).exclude(pk=obj.pk).exists():
        raise HttpError(409, "Mahasiswa sudah terdaftar pada Course ini")
    obj.student = student
    obj.course = course
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError:
        raise HttpError(409, "Enrollment sudah tersedia")
    return to_enrollment_out(obj)


@api.get("/enrollments", auth=jwt_auth, response=list[EnrollmentOut])
def list_enrollments(request, limit: int = 20):
    limit = max(1, min(limit, 100))
    data = Enrollment.objects.select_related("student", "course")
    if request.auth.role == "STUDENT":
        data = data.filter(student=request.auth)
    elif request.auth.role == "LECTURER":
        data = data.filter(course__lecturer=request.auth)
    elif request.auth.role != "ADMIN":
        raise HttpError(403, "Forbidden")
    data = data.order_by("id")[:limit]
    return [to_enrollment_out(x) for x in data]


@api.get(
    "/enrollments/{enrollment_id}", auth=jwt_auth, response=EnrollmentOut
)
def detail_enrollment(request, enrollment_id: int):
    obj = get_object_or_404(
        Enrollment.objects.select_related("student", "course"),
        pk=enrollment_id,
    )
    if request.auth.role == "STUDENT":
        if obj.student_id != request.auth.pk:
            raise HttpError(403, "Forbidden")
    elif request.auth.role == "LECTURER":
        if obj.course.lecturer_id != request.auth.pk:
            raise HttpError(403, "Forbidden")
    elif request.auth.role != "ADMIN":
        raise HttpError(403, "Forbidden")
    return to_enrollment_out(obj)


@api.post("/enrollments", auth=jwt_auth, response={201: EnrollmentOut})
def create_enrollment(request, payload: EnrollmentIn):
    require_roles(request.auth, "ADMIN", "STUDENT")
    if request.auth.role == "STUDENT":
        if payload.student_id != request.auth.pk:
            raise HttpError(
                403, "Mahasiswa hanya boleh mendaftarkan dirinya sendiri"
            )
    result = save_enrollment(Enrollment(), payload.student_id, payload.course_id)
    return 201, result


@api.put(
    "/enrollments/{enrollment_id}", auth=jwt_auth, response=EnrollmentOut
)
def update_enrollment(request, enrollment_id: int, payload: EnrollmentIn):
    require_roles(request.auth, "ADMIN")
    obj = get_object_or_404(Enrollment, pk=enrollment_id)
    return save_enrollment(obj, payload.student_id, payload.course_id)


@api.patch(
    "/enrollments/{enrollment_id}", auth=jwt_auth, response=EnrollmentOut
)
def patch_enrollment(request, enrollment_id: int, payload: EnrollmentPatch):
    require_roles(request.auth, "ADMIN")
    obj = get_object_or_404(Enrollment, pk=enrollment_id)
    data = payload.dict(exclude_unset=True)
    student_id = data.get("student_id", obj.student_id)
    course_id = data.get("course_id", obj.course_id)
    if student_id is None or course_id is None:
        raise HttpError(400, "Student dan Course tidak boleh null")
    return save_enrollment(obj, student_id, course_id)


@api.delete(
    "/enrollments/{enrollment_id}", auth=jwt_auth, response={204: None}
)
def delete_enrollment(request, enrollment_id: int):
    require_roles(request.auth, "ADMIN")
    obj = get_object_or_404(Enrollment, pk=enrollment_id)
    obj.delete()
    return 204, None


# ===========================================================================
# Lesson (Modul 8 LAB B + invalidation Modul 9)
# ===========================================================================
class LessonOut(Schema):
    id: int
    course_id: int
    course_code: str
    title: str
    content: str
    order: int


class LessonIn(Schema):
    course_id: int
    title: str
    content: str = ""
    order: int = 1


class LessonPatch(Schema):
    course_id: int | None = None
    title: str | None = None
    content: str | None = None
    order: int | None = None


def to_lesson_out(lesson):
    return {
        "id": lesson.id,
        "course_id": lesson.course_id,
        "course_code": lesson.course.code,
        "title": lesson.title,
        "content": lesson.content,
        "order": lesson.order,
    }


@api.get("/lessons", auth=jwt_auth, response=list[LessonOut])
def list_lessons(request, limit: int = 20):
    limit = max(1, min(limit, 100))
    lessons = Lesson.objects.select_related("course")
    if request.auth.role == "STUDENT":
        lessons = lessons.filter(course__enrollments__student=request.auth)
    elif request.auth.role == "LECTURER":
        lessons = lessons.filter(course__lecturer=request.auth)
    elif request.auth.role != "ADMIN":
        raise HttpError(403, "Forbidden")
    lessons = lessons.order_by("course_id", "order")[:limit]
    return [to_lesson_out(lesson) for lesson in lessons]


@api.get("/lessons/{lesson_id}", auth=jwt_auth, response=LessonOut)
def detail_lesson(request, lesson_id: int):
    lesson = get_object_or_404(
        Lesson.objects.select_related("course"), pk=lesson_id
    )
    if not can_view_course_content(request.auth, lesson.course):
        raise HttpError(403, "Forbidden")
    return to_lesson_out(lesson)


@api.post("/lessons", auth=jwt_auth, response={201: LessonOut})
def create_lesson(request, payload: LessonIn):
    require_roles(request.auth, "ADMIN", "LECTURER")
    course = get_object_or_404(Course, pk=payload.course_id)
    if not can_manage_course(request.auth, course):
        raise HttpError(403, "Forbidden")
    if not payload.title.strip():
        raise HttpError(400, "Judul Lesson wajib diisi")
    if payload.order < 1:
        raise HttpError(400, "Urutan Lesson minimal 1")
    try:
        with transaction.atomic():
            lesson = Lesson.objects.create(
                course=course,
                title=payload.title.strip(),
                content=payload.content,
                order=payload.order,
            )
    except IntegrityError:
        raise HttpError(
            400, "Nomor urutan Lesson sudah digunakan pada Course ini"
        )
    invalidate_lessons_cache(course.pk)
    return 201, to_lesson_out(lesson)


@api.put("/lessons/{lesson_id}", auth=jwt_auth, response=LessonOut)
def update_lesson(request, lesson_id: int, payload: LessonIn):
    require_roles(request.auth, "ADMIN", "LECTURER")
    lesson = get_object_or_404(
        Lesson.objects.select_related("course"), pk=lesson_id
    )
    if not can_manage_course(request.auth, lesson.course):
        raise HttpError(403, "Forbidden")
    course = get_object_or_404(Course, pk=payload.course_id)
    if not can_manage_course(request.auth, course):
        raise HttpError(403, "Tidak boleh memindahkan Lesson ke Course lain")
    if not payload.title.strip():
        raise HttpError(400, "Judul Lesson wajib diisi")
    if payload.order < 1:
        raise HttpError(400, "Urutan Lesson minimal 1")
    old_course_id = lesson.course_id
    try:
        with transaction.atomic():
            lesson.course = course
            lesson.title = payload.title.strip()
            lesson.content = payload.content
            lesson.order = payload.order
            lesson.save()
    except IntegrityError:
        raise HttpError(
            400, "Nomor urutan Lesson sudah digunakan pada Course ini"
        )
    invalidate_lessons_cache(old_course_id, course.pk)  # asal + tujuan
    return to_lesson_out(lesson)


@api.patch("/lessons/{lesson_id}", auth=jwt_auth, response=LessonOut)
def patch_lesson(request, lesson_id: int, payload: LessonPatch):
    require_roles(request.auth, "ADMIN", "LECTURER")
    lesson = get_object_or_404(
        Lesson.objects.select_related("course"), pk=lesson_id
    )
    if not can_manage_course(request.auth, lesson.course):
        raise HttpError(403, "Forbidden")
    data = payload.dict(exclude_unset=True)
    if not data:
        raise HttpError(400, "Tidak ada data yang diperbarui")
    if "title" in data:
        if data["title"] is None or not data["title"].strip():
            raise HttpError(400, "Judul Lesson tidak boleh kosong")
        data["title"] = data["title"].strip()
    if "order" in data:
        if data["order"] is None or data["order"] < 1:
            raise HttpError(400, "Urutan Lesson minimal 1")
    if "content" in data and data["content"] is None:
        raise HttpError(400, "Konten Lesson tidak boleh null")
    old_course_id = lesson.course_id
    if "course_id" in data:
        course_id = data.pop("course_id")
        if course_id is None:
            raise HttpError(400, "Course tidak boleh null")
        course = get_object_or_404(Course, pk=course_id)
        if not can_manage_course(request.auth, course):
            raise HttpError(
                403, "Tidak boleh memindahkan Lesson ke Course lain"
            )
        lesson.course = course
    try:
        with transaction.atomic():
            for field, value in data.items():
                setattr(lesson, field, value)
            lesson.save()
    except IntegrityError:
        raise HttpError(
            400, "Nomor urutan Lesson sudah digunakan pada Course ini"
        )
    invalidate_lessons_cache(old_course_id, lesson.course_id)
    return to_lesson_out(lesson)


@api.delete("/lessons/{lesson_id}", auth=jwt_auth, response={204: None})
def delete_lesson(request, lesson_id: int):
    require_roles(request.auth, "ADMIN", "LECTURER")
    lesson = get_object_or_404(
        Lesson.objects.select_related("course"), pk=lesson_id
    )
    if not can_manage_course(request.auth, lesson.course):
        raise HttpError(403, "Forbidden")
    course_id = lesson.course_id
    lesson.delete()
    invalidate_lessons_cache(course_id)
    return 204, None


# ===========================================================================
# Assignment (Modul 8 LAB C + invalidation Modul 9)
# ===========================================================================
class AssignmentOut(Schema):
    id: int
    course_id: int
    course_code: str
    title: str
    description: str
    deadline: datetime


class AssignmentIn(Schema):
    course_id: int
    title: str
    description: str = ""
    deadline: datetime


class AssignmentPatch(Schema):
    course_id: int | None = None
    title: str | None = None
    description: str | None = None
    deadline: datetime | None = None


def to_assignment_out(obj):
    return {
        "id": obj.id,
        "course_id": obj.course_id,
        "course_code": obj.course.code,
        "title": obj.title,
        "description": obj.description,
        "deadline": obj.deadline,
    }


def save_assignment(obj, data, user):
    if not data:
        raise HttpError(400, "Tidak ada data yang diperbarui")
    old_course_id = obj.course_id  # None bila Assignment baru
    if "course_id" in data:
        if data["course_id"] is None:
            raise HttpError(400, "Course tidak boleh null")
        course = get_object_or_404(Course, pk=data["course_id"])
        if not can_manage_course(user, course):
            raise HttpError(
                403, "Tidak memiliki hak akses terhadap Course tujuan"
            )
        if obj.pk and obj.course_id != course.pk:
            if Submission.objects.filter(assignment=obj).exists():
                raise HttpError(
                    409,
                    "Assignment yang memiliki Submission tidak boleh dipindahkan",
                )
        obj.course = course
    if "title" in data:
        title = data["title"]
        if title is None or not title.strip():
            raise HttpError(400, "Judul wajib diisi")
        obj.title = title.strip()
    if "description" in data:
        if data["description"] is None:
            raise HttpError(400, "Deskripsi tidak boleh null")
        obj.description = data["description"]
    if "deadline" in data:
        deadline = data["deadline"]
        if deadline is None:
            raise HttpError(400, "Deadline tidak boleh null")
        if timezone.is_naive(deadline):
            deadline = timezone.make_aware(deadline)
        obj.deadline = deadline
    with transaction.atomic():
        obj.save()
    invalidate_assignments_cache(old_course_id, obj.course_id)  # asal + tujuan
    return to_assignment_out(obj)


@api.get("/assignments", auth=jwt_auth, response=list[AssignmentOut])
def list_assignments(request, limit: int = 20):
    limit = max(1, min(limit, 100))
    data = Assignment.objects.select_related("course")
    if request.auth.role == "STUDENT":
        data = data.filter(course__enrollments__student=request.auth)
    elif request.auth.role == "LECTURER":
        data = data.filter(course__lecturer=request.auth)
    elif request.auth.role != "ADMIN":
        raise HttpError(403, "Forbidden")
    data = data.order_by("id")[:limit]
    return [to_assignment_out(x) for x in data]


@api.get(
    "/assignments/{assignment_id}", auth=jwt_auth, response=AssignmentOut
)
def detail_assignment(request, assignment_id: int):
    obj = get_object_or_404(
        Assignment.objects.select_related("course"), pk=assignment_id
    )
    if not can_view_course_content(request.auth, obj.course):
        raise HttpError(403, "Forbidden")
    return to_assignment_out(obj)


@api.post("/assignments", auth=jwt_auth, response={201: AssignmentOut})
def create_assignment(request, payload: AssignmentIn):
    require_roles(request.auth, "ADMIN", "LECTURER")
    result = save_assignment(Assignment(), payload.dict(), request.auth)
    return 201, result


@api.put(
    "/assignments/{assignment_id}", auth=jwt_auth, response=AssignmentOut
)
def update_assignment(request, assignment_id: int, payload: AssignmentIn):
    require_roles(request.auth, "ADMIN", "LECTURER")
    obj = get_object_or_404(
        Assignment.objects.select_related("course"), pk=assignment_id
    )
    if not can_manage_course(request.auth, obj.course):
        raise HttpError(403, "Forbidden")
    return save_assignment(obj, payload.dict(), request.auth)


@api.patch(
    "/assignments/{assignment_id}", auth=jwt_auth, response=AssignmentOut
)
def patch_assignment(
    request, assignment_id: int, payload: AssignmentPatch
):
    require_roles(request.auth, "ADMIN", "LECTURER")
    obj = get_object_or_404(
        Assignment.objects.select_related("course"), pk=assignment_id
    )
    if not can_manage_course(request.auth, obj.course):
        raise HttpError(403, "Forbidden")
    return save_assignment(
        obj, payload.dict(exclude_unset=True), request.auth
    )


@api.delete(
    "/assignments/{assignment_id}", auth=jwt_auth, response={204: None}
)
def delete_assignment(request, assignment_id: int):
    require_roles(request.auth, "ADMIN", "LECTURER")
    obj = get_object_or_404(
        Assignment.objects.select_related("course"), pk=assignment_id
    )
    if not can_manage_course(request.auth, obj.course):
        raise HttpError(403, "Forbidden")
    course_id = obj.course_id
    obj.delete()  # CASCADE: Submission terkait ikut terhapus
    invalidate_assignments_cache(course_id)
    return 204, None


# ===========================================================================
# Submission (Modul 8 LAB D)
# Submission & Enrollment TIDAK di-cache (data privat / berubah cepat).
# ===========================================================================
class SubmissionOut(Schema):
    id: int
    assignment_id: int
    assignment_title: str
    student_id: int
    student_username: str
    content: str
    submitted_at: datetime
    grade: Decimal | None = None


class SubmissionIn(Schema):
    assignment_id: int
    student_id: int
    content: str = ""
    grade: Decimal | None = None


class SubmissionPatch(Schema):
    assignment_id: int | None = None
    student_id: int | None = None
    content: str | None = None
    grade: Decimal | None = None


def to_submission_out(obj):
    return {
        "id": obj.id,
        "assignment_id": obj.assignment_id,
        "assignment_title": obj.assignment.title,
        "student_id": obj.student_id,
        "student_username": obj.student.username,
        "content": obj.content,
        "submitted_at": obj.submitted_at,
        "grade": obj.grade,
    }


def save_submission(obj, data, user):
    if not data:
        raise HttpError(400, "Tidak ada data yang diperbarui")
    require_roles(user, "ADMIN", "LECTURER", "STUDENT")
    is_new = obj.pk is None

    # --- Hak akses LECTURER: hanya boleh PATCH grade di Course sendiri
    if user.role == "LECTURER":
        if is_new:
            raise HttpError(403, "Dosen tidak boleh membuat Submission")
        if not can_grade_submission(user, obj):
            raise HttpError(403, "Forbidden")
        if set(data.keys()) != {"grade"}:
            raise HttpError(403, "Dosen hanya boleh mengubah nilai")

    # --- Hak akses STUDENT
    elif user.role == "STUDENT":
        if "grade" in data:
            raise HttpError(403, "Mahasiswa tidak boleh mengubah nilai")
        if is_new:
            if data.get("student_id") != user.pk:
                raise HttpError(
                    403, "Mahasiswa hanya boleh mengirim jawaban sendiri"
                )
        else:
            if obj.student_id != user.pk:
                raise HttpError(403, "Forbidden")
            if obj.grade is not None:
                raise HttpError(
                    403, "Submission yang sudah dinilai tidak boleh diubah"
                )
            if (
                "assignment_id" in data
                and data["assignment_id"] != obj.assignment_id
            ):
                raise HttpError(
                    403, "Mahasiswa tidak boleh mengganti Assignment"
                )
            if "student_id" in data and data["student_id"] != user.pk:
                raise HttpError(
                    403, "Mahasiswa hanya boleh mengirim jawaban sendiri"
                )

    if is_new and ("assignment_id" not in data or "student_id" not in data):
        raise HttpError(400, "assignment_id dan student_id wajib diisi")

    # --- Validasi relasi
    if "assignment_id" in data:
        if data["assignment_id"] is None:
            raise HttpError(400, "Assignment tidak boleh null")
        obj.assignment = get_object_or_404(
            Assignment.objects.select_related("course"),
            pk=data["assignment_id"],
        )
    if "student_id" in data:
        if data["student_id"] is None:
            raise HttpError(400, "Student tidak boleh null")
        obj.student = get_student(data["student_id"])

    # Keanggotaan Course dicek saat dibuat / assignment atau student diganti.
    # Tidak dicek ulang saat dosen memberi nilai, supaya nilai tetap bisa
    # diberikan walau mahasiswa kemudian dicabut dari Course.
    if is_new or "assignment_id" in data or "student_id" in data:
        enrolled = Enrollment.objects.filter(
            student_id=obj.student_id,
            course_id=obj.assignment.course_id,
        ).exists()
        if not enrolled:
            raise HttpError(
                403, "Mahasiswa belum terdaftar pada Course tugas ini"
            )

    if "content" in data:
        if data["content"] is None:
            raise HttpError(400, "Content tidak boleh null")
        obj.content = data["content"]

    if "grade" in data:
        grade = data["grade"]
        if grade is not None:
            if not grade.is_finite() or not (0 <= grade <= 100):
                raise HttpError(400, "Nilai harus antara 0 dan 100")
            if grade != grade.quantize(Decimal("0.01")):
                raise HttpError(400, "Nilai maksimal dua angka desimal")
        obj.grade = grade

    with transaction.atomic():
        if is_new:
            obj.save()
        elif user.role == "LECTURER":
            obj.save(update_fields=["grade"])
        elif user.role == "STUDENT":
            obj.save(update_fields=["content"])
        else:
            obj.save()
    return to_submission_out(obj)


@api.get("/submissions", auth=jwt_auth, response=list[SubmissionOut])
def list_submissions(request, limit: int = 20):
    limit = max(1, min(limit, 100))
    data = Submission.objects.select_related("assignment__course", "student")
    if request.auth.role == "STUDENT":
        data = data.filter(student=request.auth)
    elif request.auth.role == "LECTURER":
        data = data.filter(assignment__course__lecturer=request.auth)
    elif request.auth.role != "ADMIN":
        raise HttpError(403, "Forbidden")
    data = data.order_by("id")[:limit]
    return [to_submission_out(x) for x in data]


@api.get(
    "/submissions/{submission_id}", auth=jwt_auth, response=SubmissionOut
)
def detail_submission(request, submission_id: int):
    obj = get_object_or_404(
        Submission.objects.select_related("assignment__course", "student"),
        pk=submission_id,
    )
    if not can_view_submission(request.auth, obj):
        raise HttpError(403, "Forbidden")
    return to_submission_out(obj)


@api.post("/submissions", auth=jwt_auth, response={201: SubmissionOut})
def create_submission(request, payload: SubmissionIn):
    require_roles(request.auth, "ADMIN", "STUDENT")
    data = payload.dict(exclude_unset=True)
    result = save_submission(Submission(), data, request.auth)
    return 201, result


@api.put(
    "/submissions/{submission_id}", auth=jwt_auth, response=SubmissionOut
)
def update_submission(
    request, submission_id: int, payload: SubmissionIn
):
    require_roles(request.auth, "ADMIN", "STUDENT")
    obj = get_object_or_404(
        Submission.objects.select_related("assignment__course", "student"),
        pk=submission_id,
    )
    if not can_view_submission(request.auth, obj):
        raise HttpError(403, "Forbidden")
    return save_submission(
        obj, payload.dict(exclude_unset=True), request.auth
    )


@api.patch(
    "/submissions/{submission_id}", auth=jwt_auth, response=SubmissionOut
)
def patch_submission(
    request, submission_id: int, payload: SubmissionPatch
):
    require_roles(request.auth, "ADMIN", "LECTURER", "STUDENT")
    obj = get_object_or_404(
        Submission.objects.select_related("assignment__course", "student"),
        pk=submission_id,
    )
    if not can_view_submission(request.auth, obj):
        raise HttpError(403, "Forbidden")
    return save_submission(
        obj, payload.dict(exclude_unset=True), request.auth
    )


@api.delete(
    "/submissions/{submission_id}", auth=jwt_auth, response={204: None}
)
def delete_submission(request, submission_id: int):
    require_roles(request.auth, "ADMIN")
    obj = get_object_or_404(Submission, pk=submission_id)
    obj.delete()
    return 204, None