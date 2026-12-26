from rest_framework.viewsets import ModelViewSet, GenericViewSet
from django_filters.rest_framework import DjangoFilterBackend
from device.filters import BaseDeviceFilter
from django.db.models import Avg
from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.generics import ListAPIView
from rest_framework.renderers import BrowsableAPIRenderer
from datetime import timedelta


from drf_excel.mixins import XLSXFileMixin
from drf_excel.renderers import XLSXRenderer

from export.mixins import ExcelModelMixin
from rest_framework.permissions import IsAuthenticated
from para_backend.apps.accounts.permissions import IsSuperUser
from para_backend.apps.device.permissions import DeviceIsActive
from para_backend.apps.device.services import InfoService


class BaseDeviceViewSet(ModelViewSet):
    permission_classes = [IsAuthenticated, IsSuperUser, DeviceIsActive]
    filter_backends = [DjangoFilterBackend]
    filterset_class = BaseDeviceFilter
    model = None
    interval = None
    lookup_field = "created_datetime"

    @property
    def device_info(self):
        return InfoService.get_device(self.device_type, self.kwargs["device_id"])

    def get_queryset(self):
        return self.queryset.filter(device_id=self.kwargs["device_id"])

    def perform_create(self, serializer):
        serializer.save(device_id=self.kwargs["device_id"])

    def get_device_info(self):
        return self.device_info
