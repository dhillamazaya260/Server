from catalog.models import Assignment, Course, Enrollment, Lesson, Submission
from users.models import User

print("=== 4a. DATA MINIMAL ===")
print("Dosen       :", User.objects.filter(role="LECTURER").count())
print("Mahasiswa   :", User.objects.filter(role="STUDENT").count())
print("Course      :", Course.objects.count())
print("Lesson PSS01:", Lesson.objects.filter(course__code="PSS01").count())
print("Enrollment  :", Enrollment.objects.count())
print("Assignment  :", Assignment.objects.count())
print("Submission  :", Submission.objects.count())

print("\n=== 4b-1. Semua Course (kode dan judul, 5 pertama) ===")
print("Total Course:", Course.objects.count())
for c in Course.objects.all()[:5]:
    print(c.code, "-", c.title)

print("\n=== 4b-2. Course yang diampu seorang dosen (suprayogi) ===")
dosen = User.objects.get(username="suprayogi")
print("Jumlah Course diampu:", dosen.courses_taught.count())
for c in dosen.courses_taught.filter(code__startswith="PSS"):
    print(c.code, "-", c.title)

print("\n=== 4b-3. Lesson milik Course PSS01 ===")
course = Course.objects.get(code="PSS01")
for lesson in course.lessons.all():
    print(lesson.order, "-", lesson.title)

print("\n=== 4b-4. Jumlah mahasiswa terdaftar pada Course PERF00000 ===")
perf = Course.objects.get(code="PERF00000")
print(perf.code, "->", perf.enrollments.count(), "mahasiswa")

print("\n=== 4b-5. Assignment milik Course PSS01 ===")
for a in course.assignments.all():
    print("-", a.title)

print("\n=== 4b-6. Submission milik Assignment 'Tugas Django ORM' ===")
tugas = Assignment.objects.get(course=course, title="Tugas Django ORM")
for s in tugas.submissions.all():
    print(s.student.username, "| nilai:", s.grade)