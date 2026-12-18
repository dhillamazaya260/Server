from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from catalog.api import api
from config.session_views import session_demo

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    path("session-demo/", session_demo),
]

# Django Debug Toolbar hanya aktif saat development
if "debug_toolbar" in settings.INSTALLED_APPS:
    urlpatterns += [
        path("__debug__/", include("debug_toolbar.urls")),
    ]