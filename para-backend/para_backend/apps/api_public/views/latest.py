from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny

from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceCategory,
    DeviceStatus,
    Granularity,
    HistoricalAccessLevel,
    LatestData,
    SubDevice,
)
from ..serializers.latest import (
    AirLatestSerializer,
    SoundLatestSerializer,
    StackLatestSerializer,
    WaterLatestSerializer,
    WeatherLatestSerializer,
)


class LatestDataByCategoryView(ListAPIView):
    """
    Latest ``PRODUCTION`` readings for a category (map + table below map).

    Access rules:
    - All granularities EXCEPT 3-minute (``granularity=0``) are unrestricted public
      (unless ``?mine=true`` is requested by an authenticated user).
    - 3-minute latest (``granularity=0``) requires authentication + station access
      via ``StationAccessService`` (unless ``settings.PUBLIC_3M_LATEST_ENABLED=True``).
    """

    category = None  # set per subclass or as_view(category="air")
    granularity = Granularity.HOURLY
    pagination_class = None
    permission_classes = [AllowAny]

    def get_granularity(self) -> int:
        raw = self.request.query_params.get("granularity")
        if raw is not None and raw.isdigit() and int(raw) in Granularity.values:
            return int(raw)
        return int(self.granularity)

    def _requires_station_access(self, granularity: int) -> bool:
        if granularity == int(Granularity.THREE_MINUTE):
            return not getattr(settings, "PUBLIC_3M_LATEST_ENABLED", False)
        mine = (self.request.query_params.get("mine") or "").strip().lower()
        return mine in ("1", "true", "yes")

    def get_queryset(self):
        granularity = self.get_granularity()
        restrict_to_user = self._requires_station_access(granularity)

        if restrict_to_user:
            user = self.request.user
            if not user or not user.is_authenticated:
                raise NotAuthenticated(
                    "Authentication is required for 3-minute latest data."
                )
            if not user.is_active:
                raise PermissionDenied("User account is inactive.")

        owner_filter = Q(
            sub_device__isnull=True,
            device__category=self.category,
            device__status=DeviceStatus.PRODUCTION,
        ) | Q(
            sub_device__isnull=False,
            sub_device__category=self.category,
            sub_device__status=DeviceStatus.PRODUCTION,
            device__status=DeviceStatus.PRODUCTION,
        )

        qs = LatestData.objects.filter(
            owner_filter,
            granularity=granularity,
            status=DataStatus.PRODUCTION,
        ).select_related("device", "sub_device", "sub_device__parent")

        if restrict_to_user and not self.request.user.is_superuser:
            allowed_devices = StationAccessService.filter_accessible_devices(
                self.request.user,
                Device.objects.filter(
                    category=self.category, status=DeviceStatus.PRODUCTION
                ),
                level=HistoricalAccessLevel.HISTORY_READ,
            ).filter(pk=OuterRef("device_id"))
            allowed_sub_devices = StationAccessService.filter_accessible_sub_devices(
                self.request.user,
                SubDevice.objects.filter(
                    category=self.category, status=DeviceStatus.PRODUCTION
                ),
                level=HistoricalAccessLevel.HISTORY_READ,
            ).filter(pk=OuterRef("sub_device_id"))
            qs = qs.filter(
                (Q(sub_device__isnull=True) & Exists(allowed_devices))
                | (Q(sub_device__isnull=False) & Exists(allowed_sub_devices))
            )

        return qs.order_by("device__province", "device__city", "device__station_name", "id")


class AirListAPIView(LatestDataByCategoryView):
    category = DeviceCategory.AIR
    granularity = Granularity.TWELVE_HOURS
    serializer_class = AirLatestSerializer


class SoundListAPIView(LatestDataByCategoryView):
    category = DeviceCategory.SOUND
    granularity = Granularity.THIRTY_MINUTE
    serializer_class = SoundLatestSerializer


class StackListAPIView(LatestDataByCategoryView):
    category = DeviceCategory.STACK
    granularity = Granularity.THREE_MINUTE
    serializer_class = StackLatestSerializer


class WeatherListAPIView(LatestDataByCategoryView):
    category = DeviceCategory.WEATHER
    granularity = Granularity.THREE_MINUTE
    serializer_class = WeatherLatestSerializer


class WaterListAPIView(LatestDataByCategoryView):
    category = DeviceCategory.WATER
    granularity = Granularity.THREE_MINUTE
    serializer_class = WaterLatestSerializer
