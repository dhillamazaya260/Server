import time

from django.core.management.base import BaseCommand
from django.db import connection
from django.db.utils import NotSupportedError
from django.test.utils import CaptureQueriesContext

from catalog.models import Course


class Command(BaseCommand):
    help = "Benchmark Minggu 5: N+1 (select_related, prefetch_related) dan EXPLAIN untuk index"

    def measure(self, label, fn):
        start = time.perf_counter()
        with CaptureQueriesContext(connection) as ctx:
            count = fn()
        elapsed = time.perf_counter() - start
        self.stdout.write(
            f"{label:<42} item={count:<4} query={len(ctx.captured_queries):<4} "
            f"waktu={elapsed:.4f} detik"
        )

    # ---------- Course + Lecturer (100 Course) ----------
    def lecturer_before(self):
        result = []
        for course in Course.objects.filter(code__startswith="PERF").order_by("code")[:100]:
            result.append((course.title, course.lecturer.username))
        return len(result)

    def lecturer_after(self):
        result = []
        courses = (
            Course.objects.filter(code__startswith="PERF")
            .order_by("code")
            .select_related("lecturer")[:100]
        )
        for course in courses:
            result.append((course.title, course.lecturer.username))
        return len(result)

    # ---------- Course + Lesson (50 Course) ----------
    def lesson_before(self):
        courses = Course.objects.filter(code__startswith="PERF").order_by("code")[:50]
        total = 0
        for course in courses:
            total += len([lesson.title for lesson in course.lessons.all()])
        return len(courses)

    def lesson_after(self):
        courses = (
            Course.objects.filter(code__startswith="PERF")
            .order_by("code")
            .prefetch_related("lessons")[:50]
        )
        total = 0
        for course in courses:
            total += len([lesson.title for lesson in course.lessons.all()])
        return len(courses)

    def handle(self, *args, **options):
        self.stdout.write(f"Total Course di database: {Course.objects.count()}\n")

        self.stdout.write("== 1. Course + Lecturer ==")
        self.measure("BEFORE (query biasa)", self.lecturer_before)
        self.measure("AFTER  (select_related)", self.lecturer_after)

        self.stdout.write("\n== 2. Course + Lesson ==")
        self.measure("BEFORE (query biasa)", self.lesson_before)
        self.measure("AFTER  (prefetch_related)", self.lesson_after)

        self.stdout.write("\n== 3. EXPLAIN Database Index ==")
        indexes = [idx.fields for idx in Course._meta.indexes]
        self.stdout.write(f"Index custom pada model Course saat ini: {indexes or 'belum ada'}\n")

        qs = Course.objects.filter(is_active=True, title="Performance Course 5001")
        try:
            plan = qs.explain(analyze=True)
        except (NotSupportedError, ValueError):
            plan = qs.explain()
        self.stdout.write(plan)
