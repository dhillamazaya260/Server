from ninja.errors import HttpError


def require_roles(user, *roles):
    if user.role not in roles:
        raise HttpError(403, "Forbidden")


def can_manage_course(user, course):
    return user.role == "ADMIN" or (
        user.role == "LECTURER" and course.lecturer_id == user.pk
    )


def is_course_participant(user, course):
    return course.enrollments.filter(student=user).exists()


def can_view_course_content(user, course):
    if user.role == "ADMIN":
        return True
    if user.role == "LECTURER":
        return course.lecturer_id == user.pk
    if user.role == "STUDENT":
        return is_course_participant(user, course)
    return False


def can_view_submission(user, submission):
    if user.role == "ADMIN":
        return True
    if user.role == "STUDENT":
        return submission.student_id == user.pk
    if user.role == "LECTURER":
        return submission.assignment.course.lecturer_id == user.pk
    return False


def can_grade_submission(user, submission):
    return user.role == "ADMIN" or (
        user.role == "LECTURER"
        and submission.assignment.course.lecturer_id == user.pk
    )