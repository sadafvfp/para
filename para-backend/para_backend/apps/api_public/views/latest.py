from django.db.models import Q
from rest_framework.generics import ListAPIView
from para_backend.apps.device.models import (
    LatestData,
    Granularity,
    DataStatus,
    DeviceStatus,
)

from ..serializers.latest import AirLatestSerializer


class LatestDataByCategoryView(ListAPIView):
    category = None  # set via as_view(category="air")
    granularity = Granularity.THREE_MINUTE  # default; overridable by query param
    pagination_class = None
    authentication_classes = []
    permission_classes = []

    def get_granularity(self):
        raw = self.request.query_params.get("granularity")
        if raw is not None and raw.isdigit() and int(raw) in Granularity.values:
            return int(raw)
        return self.granularity

    def get_queryset(self):
        owner_filter = Q(
            device__category=self.category,
            device__status=DeviceStatus.PRODUCTION,
        ) | Q(
            sub_device__category=self.category,
            sub_device__status=DeviceStatus.PRODUCTION,
        )

        return LatestData.objects.filter(
            owner_filter,
            granularity=self.get_granularity(),
            status=DataStatus.PRODUCTION,
        ).select_related("device", "sub_device")


class AirListAPIView(LatestDataByCategoryView):
    category = "air"
    serializer_class = AirLatestSerializer
