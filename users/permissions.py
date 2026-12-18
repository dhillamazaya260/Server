from ninja.errors import HttpError


def require_roles(user, *roles):
    if user.role not in roles:
        raise HttpError(403, "Forbidden")


def can_manage_course(user, course):
    return user.role == "ADMIN" or (
        user.role == "LECTURER"
        and course.lecturer_id == user.pk
    )