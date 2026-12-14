from django.urls import path, include
from . import urlpatterns
from ..views import RobotsBlockView

urlpatterns += [
    path("kwz/", include("para_backend.apps.api_public.urls")),
    path("auth/", include("dj_rest_auth.urls")),
    path("robots.txt", RobotsBlockView.as_view(), name="robots"),
]
