import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from ninja.security import HttpBearer

User = get_user_model()


class JWTAuth(HttpBearer):
    def authenticate(self, request, token):
        try:
            payload = jwt.decode(
                token, settings.JWT_SECRET, algorithms=["HS256"]
            )
            return User.objects.get(
                pk=int(payload["sub"]), is_active=True
            )
        except (jwt.InvalidTokenError, KeyError, ValueError,
                TypeError, User.DoesNotExist):
            return None


jwt_auth = JWTAuth()