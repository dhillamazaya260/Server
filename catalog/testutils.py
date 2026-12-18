"""Helper bersama untuk test API (bukan TestCase, tidak dijalankan sendiri)."""
from users.models import User
from users.security import create_access_token


class APIMixin:
    PASSWORD = "TestPass123!"

    def make_user(self, username, role):
        return User.objects.create_user(
            username=username, password=self.PASSWORD, role=role
        )

    def auth(self, user):
        return {"HTTP_AUTHORIZATION": "Bearer " + create_access_token(user)}

    def call(self, method, url, user=None, data=None):
        kwargs = {}
        if user is not None:
            kwargs.update(self.auth(user))
        if data is not None:
            kwargs.update(data=data, content_type="application/json")
        return getattr(self.client, method)(url, **kwargs)