from django.urls import path, re_path

from .views import (
    ESPSAPIView,
    ESPSBatchAPIView,
    KitAPIView,
    KitBatchAPIView,
    MultiGasAPIView,
    MultiGasBatchAPIView,
    OPSGAAPIView,
    OPSGABatchAPIView,
    OSPLAPIView,
    OSPLBatchAPIView,
    OSPLC1APIView,
    OSPLC1BatchAPIView,
    OSPMAPIView,
    OSPMBatchAPIView,
    PHmeterAPIView,
    PHmeterBatchAPIView,
    SAPAAPIView,
    SAPABatchAPIView,
    SATA2APIView,
    SATA2BatchAPIView,
    SATAAPIView,
    SATABatchAPIView,
    test_api,
)

urlpatterns = [
    # Air & Weather
    re_path(r"^SAPA/?$", SAPAAPIView.as_view(), name="ingest_sapa"),
    re_path(r"^SAPA/batch/?$", SAPABatchAPIView.as_view(), name="batch_sapa"),
    re_path(r"^OSPM/?$", OSPMAPIView.as_view(), name="ingest_ospm"),
    re_path(r"^OSPM/batch/?$", OSPMBatchAPIView.as_view(), name="batch_ospm"),
    re_path(r"^ESPS/?$", ESPSAPIView.as_view(), name="ingest_esps"),
    re_path(r"^ESPS/batch/?$", ESPSBatchAPIView.as_view(), name="batch_esps"),
    re_path(r"^SATA/?$", SATAAPIView.as_view(), name="ingest_sata"),
    re_path(r"^SATA/batch/?$", SATABatchAPIView.as_view(), name="batch_sata"),
    re_path(r"^SATA2/?$", SATA2APIView.as_view(), name="ingest_sata2"),
    re_path(r"^SATA2/batch/?$", SATA2BatchAPIView.as_view(), name="batch_sata2"),
    # Sound
    re_path(r"^OSPL/?$", OSPLAPIView.as_view(), name="ingest_ospl"),
    re_path(r"^OSPL/batch/?$", OSPLBatchAPIView.as_view(), name="batch_ospl"),
    re_path(r"^OSPLC1/?$", OSPLC1APIView.as_view(), name="ingest_osplc1"),
    re_path(r"^OSPLC1/batch/?$", OSPLC1BatchAPIView.as_view(), name="batch_osplc1"),
    # Stack
    re_path(r"^OPSGA/?$", OPSGAAPIView.as_view(), name="ingest_opsga"),
    re_path(r"^OPSGA/batch/?$", OPSGABatchAPIView.as_view(), name="batch_opsga"),
    # Water
    re_path(r"^PHmeter/?$", PHmeterAPIView.as_view(), name="ingest_phmeter"),
    re_path(r"^PHmeter/batch/?$", PHmeterBatchAPIView.as_view(), name="batch_phmeter"),
    # Sub-devices
    re_path(r"^Kit/?$", KitAPIView.as_view(), name="ingest_kit"),
    re_path(r"^Kit/batch/?$", KitBatchAPIView.as_view(), name="batch_kit"),
    re_path(r"^MultiGas/?$", MultiGasAPIView.as_view(), name="ingest_multigas"),
    re_path(r"^MultiGas/batch/?$", MultiGasBatchAPIView.as_view(), name="batch_multigas"),
    # Diagnostics
    path("test/", test_api, name="ingest_test"),
]
