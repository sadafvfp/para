from functools import cached_property

from django.db.models import Count
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceCategory,
    DeviceStatus,
    HistoricalAccessLevel,
    LatestData,
    SubDevice,
)
from para_backend.apps.device.permissions import DeviceIsActive, HasDeviceAccess
from para_backend.apps.device.services import InfoService
from ..serializers.base import AccessibleStationSerializer
from ..serializers.station import StationSerializer


class StationListAPIView(APIView):
    """
    Single-station detail endpoint for authenticated users with access to the station.

    Returns ``device`` metadata (zero extra queries beyond authorization lookup),
    all ``PRODUCTION`` granularities for the station from ``device_latestdata``
    (with end-of-bucket display timestamps), and any active accessible sub-devices
    with their latest readings.
    """

    permission_classes = [IsAuthenticated, HasDeviceAccess, DeviceIsActive]
    required_access_level = HistoricalAccessLevel.HISTORY_READ

    @cached_property
    def device_info(self):
        category = self.kwargs["category"]
        slug = self.kwargs["slug"]
        return InfoService.get_device_by_category_slug(category, slug)

    def get(self, request, *args, **kwargs):
        device = self.device_info
        main_readings = (
            LatestData.objects.filter(
                status=DataStatus.PRODUCTION,
                device=device,
                sub_device__isnull=True,
            )
            .select_related("device")
            .order_by("granularity")
        )

        accessible_subs = list(
            StationAccessService.filter_accessible_sub_devices(
                request.user,
                SubDevice.objects.filter(parent=device)
                .exclude(status=DeviceStatus.DEACTIVATED)
                .select_related("parent"),
                level=self.required_access_level,
            ).order_by("device_type", "id")
        )

        sub_readings_by_id: dict[int, list[LatestData]] = {}
        if accessible_subs:
            sub_qs = (
                LatestData.objects.filter(
                    status=DataStatus.PRODUCTION,
                    sub_device_id__in=[s.pk for s in accessible_subs],
                )
                .select_related("device", "sub_device", "sub_device__parent")
                .order_by("granularity")
            )
            for row in sub_qs:
                sub_readings_by_id.setdefault(row.sub_device_id, []).append(row)

        ctx = {"request": request, "view": self}
        return Response(
            {
                "device": AccessibleStationSerializer(device, context=ctx).data,
                "granularities": StationSerializer(
                    main_readings, many=True, context=ctx
                ).data,
                "sub_devices": [
                    {
                        "id": sub.pk,
                        "device_type": sub.device_type,
                        "category": sub.category,
                        "status": sub.status,
                        "readings": StationSerializer(
                            sub_readings_by_id.get(sub.pk, []),
                            many=True,
                            context=ctx,
                        ).data,
                    }
                    for sub in accessible_subs
                ],
            }
        )


class AccessibleStationsListAPIView(ListAPIView):
    """
    Lists all active stations the authenticated user is authorized to query for
    historical data, enforced strictly at the SQL queryset level.

    Supports optional ``?category=air|sound|stack|weather|water`` filtering.
    """

    permission_classes = [IsAuthenticated]
    serializer_class = AccessibleStationSerializer
    pagination_class = None

    def get_queryset(self):
        qs = Device.objects.exclude(status=DeviceStatus.DEACTIVATED)
        category = self.request.query_params.get("category")
        if category:
            if category not in DeviceCategory.values:
                return qs.none()
            qs = qs.filter(category=category)
        return StationAccessService.filter_accessible_devices(
            self.request.user,
            qs,
            level=HistoricalAccessLevel.HISTORY_READ,
        ).order_by("category", "province", "city", "station_name", "id")


class CategoryCountsAPIView(APIView):
    """
    Public aggregate count of active (``PRODUCTION``) stations per device category.

    Returns only integer counts (no station names, locations, or readings), so
    all five monitoring categories can be summarized on the public homepage
    without exposing restricted station metadata or requiring authentication.
    """

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        counts = {category.value: 0 for category in DeviceCategory}
        rows = (
            Device.objects.filter(status=DeviceStatus.PRODUCTION)
            .values("category")
            .annotate(count=Count("id"))
        )
        for row in rows:
            cat = row["category"]
            if cat in counts:
                counts[cat] = int(row["count"])

        return Response(
            {
                "counts": counts,
                "total": sum(counts.values()),
            }
        )
