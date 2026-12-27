#!/usr/bin/env python
# vim: ai ts=4 sts=4 et sw=4

from dj_rest_auth.views import LogoutView
from django.apps import apps
from django.conf import settings
from django.urls import include, path

from para_backend.apps.accounts.views import (
    AuthSessionView,
    CsrfTokenView,
    CustomLoginView,
)
from . import urlpatterns as base_urlpatterns
from ..views import RobotsBlockView

# Panel API surface:
# - Reuses the same rate-limited session login/logout & CSRF/me endpoints.
# - Hosts complete superuser user management + station access management under `accounts/`.
# - Django Admin is only mounted when `ENABLE_DJANGO_ADMIN=True` (emergency / dev use)
#   and `django.contrib.admin` is installed.
urlpatterns = [
    *base_urlpatterns,
    path("auth/csrf/", CsrfTokenView.as_view(), name="panel-auth-csrf"),
    path("auth/me/", AuthSessionView.as_view(), name="panel-auth-me"),
    path("auth/login/", CustomLoginView.as_view(), name="panel-login"),
    path("auth/logout/", LogoutView.as_view(), name="panel-logout"),
    path("accounts/", include("para_backend.apps.accounts.urls")),
    path("aqms/", include("para_backend.apps.aqms.urls")),
    path("survey/", include("para_backend.apps.survey.urls_panel")),
    path("", include("para_backend.apps.api_panel.urls")),
    path("robots.txt", RobotsBlockView.as_view(), name="robots"),
]

if getattr(settings, "ENABLE_DJANGO_ADMIN", False) and apps.is_installed("django.contrib.admin"):
    from django.contrib import admin

    admin.autodiscover()
    urlpatterns.append(path("admin/", admin.site.urls))
