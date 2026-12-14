from rest_framework.generics import ListAPIView
from functools import cached_property
from rest_framework.permissions import IsAuthenticated

from para_backend.apps.device.models import LatestData, DataStatus
from para_backend.apps.device.services import InfoService
from para_backend.apps.device.permissions import DeviceIsActive, HasDeviceAccess
from ..serializers.station import StationSerializer


class StationListAPIView(ListAPIView):
    # authentication_classes = [SessionAuthentication,IsAuthenticated]
    permission_classes = [DeviceIsActive, HasDeviceAccess, IsAuthenticated]
    # permission_classes = [DeviceIsActive]
    serializer_class = StationSerializer
    pagination_class = None

    @cached_property
    def device_info(self):
        category = self.kwargs["category"]
        slug = self.kwargs["slug"]
        return InfoService.get_device_by_category_slug(category, slug)

    def get_queryset(self):

        return LatestData.objects.filter(
            status=DataStatus.PRODUCTION, device=self.device_info.id
        )
