from django.urls import path
from ..views.latest import AirListAPIView
from ..views.history import AirHistoryOnlineListAPIView
from ..views.excel import AirExcelOnlineListAPIView
from ..views.station import StationListAPIView

urlpatterns = [
    path("air/", AirListAPIView.as_view()),
    path(
        "history/<str:category>/online/<str:slug>/",
        AirHistoryOnlineListAPIView.as_view(),
    ),
    path(
        "excel/<str:category>/online/<str:slug>/",
        AirExcelOnlineListAPIView.as_view(),
    ),
    path("station/<str:category>/<str:slug>/", StationListAPIView.as_view()),
]
