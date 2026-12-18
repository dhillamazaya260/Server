from django.contrib.auth import authenticate
from ninja import Router, Schema

from users.auth import jwt_auth
from users.security import create_access_token

router = Router(tags=["Authentication"])


class LoginIn(Schema):
    username: str
    password: str


@router.post("/login", response={200: dict, 401: dict})
def login(request, payload: LoginIn):
    user = authenticate(
        username=payload.username, password=payload.password
    )
    if user is None or not user.is_active:
        return 401, {"detail": "Invalid credentials"}
    return 200, {
        "access_token": create_access_token(user),
        "token_type": "bearer"
    }


@router.get("/me", auth=jwt_auth)
def me(request):
    user = request.auth
    return {"id": user.pk, "username": user.username,
            "role": user.role}