from django.urls import path
from .views import login, insert

urlpatterns = [path("login/", login), path("insert/", insert)]
