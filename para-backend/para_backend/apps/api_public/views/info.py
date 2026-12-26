from rest_framework.viewsets import ModelViewSet

from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import Device
from para_backend.apps.device.permissions import IsSuperuserOrAuthenticatedReadOnly
from ..serializers.info import DeviceInfoSerializer


class DeviceInfoModelViewSet(ModelViewSet):
    serializer_class = DeviceInfoSerializer
    permission_classes = [IsSuperuserOrAuthenticatedReadOnly]
    lookup_field = "pk"

    def get_queryset(self):
        return StationAccessService.filter_accessible_devices(
            self.request.user,
            Device.objects.all(),
        )
