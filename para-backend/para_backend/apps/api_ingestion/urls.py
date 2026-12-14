from django.urls import path

from .views import (
    SAPAAPIView,
    OSPMAPIView,
    ESPSAPIView,
    OSPLAPIView,
    test_api,
    KitAPIView,
    MultiGasAPIView,
)

urlpatterns = [
    path("SAPA/", SAPAAPIView.as_view()),
    path("OSPM/", OSPMAPIView.as_view()),
    path("ESPS/", ESPSAPIView.as_view()),
    path("OSPL/", OSPLAPIView.as_view()),
    path("test/", test_api),
    path("Kit/", KitAPIView.as_view()),
    path("MultiGas/", MultiGasAPIView.as_view()),
]
