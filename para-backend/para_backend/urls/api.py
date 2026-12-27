from dj_rest_auth.views import LogoutView
from django.urls import include, path

from para_backend.apps.accounts.views import (
    AuthSessionView,
    CsrfTokenView,
    CustomLoginView,
)
from . import urlpatterns as base_urlpatterns
from ..views import RobotsBlockView

# Public API surface:
# - Auth is strictly read-only session check + CSRF + login/logout (public users
#   cannot modify their profile, username, password, or station permissions).
# - User management & station access administration live under `para_backend.urls.panel`.
urlpatterns = [
    *base_urlpatterns,
    path("kwz/", include("para_backend.apps.api_public.urls")),
    path("survey/", include("para_backend.apps.survey.urls_public")),
    path("auth/csrf/", CsrfTokenView.as_view(), name="auth-csrf"),
    path("auth/me/", AuthSessionView.as_view(), name="auth-me"),
    path("auth/login/", CustomLoginView.as_view(), name="custom_login"),
    path("auth/logout/", LogoutView.as_view(), name="auth_logout"),
    path("robots.txt", RobotsBlockView.as_view(), name="robots"),
]
