from django.urls import path
from . import views

urlpatterns = [
    path("SAPA", views.get_SAPA_new, name="get_SAPA"),
    path("OSPM", views.get_OSPM_new, name="get_OSPM"),
    path("ESPS", views.get_ESPS_new, name="get_ESPS"),
    path("SATA", views.get_SATA_new, name="get_SATA"),
    path("OPSGA", views.get_OPSGA, name="get_OPSGA"),
    path("bnzn", views.get_BNZN, name="get_BNZN"),
    path("Kit_HAVA",views.get_KitHava,name="get_KitHava"),
    path("OSPL", views.get_OSPL_new, name="get_OSPL")
]
