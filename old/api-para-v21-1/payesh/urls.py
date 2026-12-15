from django.urls import path, re_path
from . import views
from .batch_ingestion import ESPSBatchAPIView, OSPMBatchAPIView, SAPABatchAPIView

urlpatterns = [
    path('api/sensor/', views.SensorDataAPI.as_view(), name='sensor_data_api'),
    path("SAPA", views.get_SAPA_new, name="get_SAPA"),
    re_path(r"^SAPA/batch/?$", SAPABatchAPIView.as_view(), name="batch_SAPA"),
    path("Estesna_Alchl", views.get_Estesna, name="get_Estesna"),
    path('factors/', views.WeightingView.as_view(), name='factors'),
    path("OSPM", views.get_OSPM_new, name="get_OSPM"),
    re_path(r"^OSPM/batch/?$", OSPMBatchAPIView.as_view(), name="batch_OSPM"),
    path("ESPS", views.get_ESPS_new, name="get_ESPS"),
    re_path(r"^ESPS/batch/?$", ESPSBatchAPIView.as_view(), name="batch_ESPS"),
    path("SATA", views.get_SATA_new, name="get_SATA"),
    path("Multi_Gas", views.get_MultiGas, name="get_MultiGas"),
    path("SATA2", views.get_SATA2, name="get_SATA2"),
    path("OPSGA", views.get_OPSGA, name="get_OPSGA"),
    path("bnzn", views.get_BNZN, name="get_BNZN"),
    path("Kit_HAVA",views.get_KitHava,name="get_KitHava"),
    path("OSPL", views.get_OSPL_new, name="get_OSPL"),
    path("OSPLC1/", views.OSPLC1APIView.as_view(), name="OSPLC1APIView"),
    path("phmeter/", views.PHmeterAPIView.as_view(), name="PHmeterAPIView"),
]
