from datetime import timedelta
from functools import cached_property, lru_cache

from django.apps import apps
from django.db import models
from django.db.models.functions import Cast, NullIf
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated

from para_backend.apps.custom.pagination import LargeResultsSetPagination
from para_backend.apps.device.filters import BucketOrderingFilter
from para_backend.apps.device.models import (
    AirNowCast,
    AirRolling24h,
    DataStatus,
    DeviceCategory,
    DeviceType,
    HistoricalAccessLevel,
    OSPLDaily,
    OSPLDaytime,
    OSPLHourly,
    OSPLNighttime,
    OSPLThirtyMin,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.device.permissions import DeviceIsActive, HasDeviceAccess
from para_backend.apps.device.registry import get_device_spec
from para_backend.apps.device.services import InfoService
from para_backend.apps.mytimescale.expressions import TimezoneTimeBucketGapFill
from ..serializers.history import (
    PublicAirAQISerializer,
    PublicAirConcentrationSerializer,
    PublicMeasurementHistorySerializer,
    QueryParamSerializer,
)

NUMERIC = (models.FloatField, models.IntegerField, models.DecimalField)

_SUB_TYPE_ALIASES = {
    "kit": SubDeviceType.KIT.value,
    "kithava": SubDeviceType.KIT.value,
    "multi_gas": SubDeviceType.MULTI_GAS.value,
    "multigas": SubDeviceType.MULTI_GAS.value,
}


@lru_cache(maxsize=None)
def get_model_field_info(model, ignore_fields):
    """ignore_fields must be a frozenset so it's hashable."""
    fields = model._meta.fields
    names = {f.name for f in fields}
    measurements = (
        frozenset(f.name for f in fields if isinstance(f, NUMERIC)) - ignore_fields
    )
    return names, measurements


class PublicBaseDeviceHistoryAPIView(ListAPIView):
    """
    Base historical & chart API view across all station categories.

    - Enforces ``[IsAuthenticated, HasDeviceAccess, DeviceIsActive]`` before
      querying TimescaleDB hypertables/CAGGs.
    - Uses timezone-aware ``time_bucket_gapfill(..., 'Asia/Tehran', start, end)``
      so hourly buckets align to exact ``:00`` Tehran time and daily buckets align
      to exact ``00:00`` Tehran time before applying ``time_add``.
    - Uses ``LargeResultsSetPagination`` (``page_size=1000``, up to ``20000``) so
      both paginated tables and chart screens reuse the same endpoints.
    """

    ignore_fields = {
        "id",
        "pk",
        "created_datetime",
        "device_id",
        "parent_device_id",
        "status",
        "error_code",
        "is_interpolated",
        "pm10_count",
        "pm25_count",
        "leq_count",
        "humidity_count",
        "pressure_count",
    }
    permission_classes = [IsAuthenticated, HasDeviceAccess, DeviceIsActive]
    required_access_level = HistoricalAccessLevel.HISTORY_READ
    pagination_class = LargeResultsSetPagination
    model = None
    allowed_categories = None  # optional tuple/frozenset of DeviceCategory values
    allowed_device_types = None  # optional tuple/frozenset of DeviceType values
    interval = None
    time_add = timedelta()
    status = None
    datetime_field = "created_datetime"
    model_name_granularity = ""
    filter_backends = [BucketOrderingFilter]

    def _resolve_category(self) -> str:
        return self.kwargs.get("category") or self.default_category

    default_category = DeviceCategory.AIR.value

    @cached_property
    def device_info(self):
        category = self._resolve_category()
        slug = self.kwargs["slug"]
        device = InfoService.get_device_by_category_slug(category, slug)
        if device is None:
            return None
        if self.allowed_categories and device.category not in self.allowed_categories:
            return None
        return device

    @cached_property
    def get_model(self):
        if self.allowed_device_types and (
            self.device_info is None
            or self.device_info.device_type not in self.allowed_device_types
        ):
            raise NotFound("This granularity is not available for this device type.")
        if self.model:
            return self.model
        if not self.model_name_granularity:
            return get_device_spec(self.device_info.device_type).model
        device_type = self.device_info.device_type
        try:
            return apps.get_model("device", f"{device_type}{self.model_name_granularity}")
        except LookupError as exc:
            raise NotFound(
                "This granularity is not available for this device type."
            ) from exc

    @cached_property
    def _field_info(self):
        return get_model_field_info(self.get_model, frozenset(self.ignore_fields))

    @cached_property
    def measurement_fields(self):
        return self._field_info[1]

    def get_query_params(self):
        query_params = QueryParamSerializer(
            data=self.request.query_params, context={"view": self}
        )
        query_params.is_valid(raise_exception=True)
        return query_params.validated_data

    def build_annotations(self) -> dict:
        annotations = {}
        for f in self.measurement_fields:
            if f.endswith("_min"):
                annotations[f] = models.Min(f)
            elif f.endswith("_max"):
                annotations[f] = models.Max(f)
            else:
                annotations[f] = models.Avg(f)
        return annotations

    def _base_filter_kwargs(self, names: set[str], filters: dict) -> dict:
        kwargs = {
            f"{self.datetime_field}__range": [
                filters["start_date"],
                filters["end_date"],
            ],
        }
        if "parent_device_id" in names and isinstance(self.device_info, SubDevice):
            kwargs["parent_device_id"] = self.device_info.parent.device_id
            kwargs["parent_device_type"] = self.device_info.parent.device_type
        else:
            kwargs["device_id"] = self.device_info.device_id
            if "device_type" in names:
                kwargs["device_type"] = self.device_info.device_type
        if "status" in names and self.status is not None:
            kwargs["status"] = self.status
        return kwargs

    def get_queryset(self):
        filters = self.get_query_params()
        names, _ = self._field_info

        qs = (
            self.get_model.objects.values(
                bucket=TimezoneTimeBucketGapFill(
                    self.datetime_field,
                    self.interval,
                    filters["start_date"],
                    filters["end_date"],
                )
            )
            .filter(**self._base_filter_kwargs(names, filters))
            .annotate(**self.build_annotations())
        )
        return qs


# Backward-compatible base alias
PublicBaseAirDeviceListAPIView = PublicBaseDeviceHistoryAPIView


# ---------------------------------------------------------------------------
# Generic online (3-minute) history view across ALL 5 main categories
# ---------------------------------------------------------------------------


class CategoryHistoryOnlineListAPIView(PublicBaseDeviceHistoryAPIView):
    """
    3-minute raw historical data for any main category
    (``air``, ``sound``, ``stack``, ``weather``, ``water``).
    """

    interval = "3 minutes"
    max_date_range = timedelta(days=18)
    status = DataStatus.PRODUCTION

    def get_serializer_class(self):
        if self.device_info is not None and self.device_info.category == DeviceCategory.AIR:
            return PublicAirConcentrationSerializer
        return PublicMeasurementHistorySerializer


# ---------------------------------------------------------------------------
# Air History Views (SAPA, SATA, OSPM, ESPS)
# ---------------------------------------------------------------------------


class AirHistoryOnlineListAPIView(CategoryHistoryOnlineListAPIView):
    default_category = DeviceCategory.AIR.value
    serializer_class = PublicAirConcentrationSerializer


class AirHistoryHourlyListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.AIR.value
    allowed_categories = frozenset({DeviceCategory.AIR.value})
    interval = "1 hour"
    time_add = timedelta(hours=1)
    datetime_field = "created_datetime"
    max_date_range = timedelta(days=366)
    model_name_granularity = "Hourly"
    serializer_class = PublicAirConcentrationSerializer


class AirHistoryDailyListAPIView(PublicBaseDeviceHistoryAPIView):
    """
    Daily EPA air quality history (yesterday 10:00 -> today 10:00 window).
    With timezone='Asia/Tehran', ``day`` (yesterday 10:00+03:30) gapfills to
    yesterday 00:00+03:30; ``time_add = +1 day +11 hours`` announces it at
    **today 11:00+03:30** matching the hourly end-of-bucket convention.
    """

    default_category = DeviceCategory.AIR.value
    allowed_categories = frozenset({DeviceCategory.AIR.value})
    interval = "1 day"
    time_add = timedelta(days=1, hours=11)
    datetime_field = "created_datetime"
    model_name_granularity = "Daily"
    max_date_range = timedelta(days=22 * 366)
    serializer_class = PublicAirAQISerializer


class AirHistoryNowCastListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.AIR.value
    allowed_categories = frozenset({DeviceCategory.AIR.value})
    model = AirNowCast
    interval = "1 hour"
    time_add = timedelta(hours=1)
    datetime_field = "created_datetime"
    max_date_range = timedelta(days=366)
    serializer_class = PublicAirAQISerializer


class AirHistoryRolling24hListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.AIR.value
    allowed_categories = frozenset({DeviceCategory.AIR.value})
    model = AirRolling24h
    interval = "1 hour"
    time_add = timedelta(hours=1)
    datetime_field = "created_datetime"
    max_date_range = timedelta(days=366)
    serializer_class = PublicAirAQISerializer


# ---------------------------------------------------------------------------
# Sound History Views (OSPL & OSPLC1)
# ---------------------------------------------------------------------------


class SoundHistoryOnlineListAPIView(CategoryHistoryOnlineListAPIView):
    default_category = DeviceCategory.SOUND.value
    allowed_categories = frozenset({DeviceCategory.SOUND.value})
    serializer_class = PublicMeasurementHistorySerializer


class SoundHistoryThirtyMinListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.SOUND.value
    allowed_categories = frozenset({DeviceCategory.SOUND.value})
    allowed_device_types = frozenset({DeviceType.OSPL.value})
    model = OSPLThirtyMin
    interval = "30 minutes"
    time_add = timedelta(minutes=30)
    max_date_range = timedelta(days=90)
    serializer_class = PublicMeasurementHistorySerializer


class SoundHistoryHourlyListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.SOUND.value
    allowed_categories = frozenset({DeviceCategory.SOUND.value})
    allowed_device_types = frozenset({DeviceType.OSPL.value})
    model = OSPLHourly
    interval = "1 hour"
    time_add = timedelta(hours=1)
    max_date_range = timedelta(days=366)
    serializer_class = PublicMeasurementHistorySerializer


class _SoundHistoryPeriodBaseAPIView(PublicBaseDeviceHistoryAPIView):
    """
    Shared base for ``OSPLDaytime`` and ``OSPLNighttime`` views whose DB views
    store ``humidity``/``pressure`` as sums alongside ``*_count``.
    """

    default_category = DeviceCategory.SOUND.value
    allowed_categories = frozenset({DeviceCategory.SOUND.value})
    allowed_device_types = frozenset({DeviceType.OSPL.value})
    interval = "1 day"
    max_date_range = timedelta(days=22 * 366)
    serializer_class = PublicMeasurementHistorySerializer

    def build_annotations(self) -> dict:
        annotations = super().build_annotations()
        annotations["humidity"] = models.Sum("humidity") / NullIf(
            Cast(models.Sum("humidity_count"), models.FloatField()),
            models.Value(0.0),
        )
        annotations["pressure"] = models.Sum("pressure") / NullIf(
            Cast(models.Sum("pressure_count"), models.FloatField()),
            models.Value(0.0),
        )
        return annotations


class SoundHistoryDaytimeListAPIView(_SoundHistoryPeriodBaseAPIView):
    model = OSPLDaytime
    time_add = timedelta()


class SoundHistoryNighttimeListAPIView(_SoundHistoryPeriodBaseAPIView):
    model = OSPLNighttime
    time_add = timedelta(hours=22)


class SoundHistoryDailyListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.SOUND.value
    allowed_categories = frozenset({DeviceCategory.SOUND.value})
    allowed_device_types = frozenset({DeviceType.OSPL.value})
    model = OSPLDaily
    interval = "1 day"
    time_add = timedelta()
    max_date_range = timedelta(days=22 * 366)
    serializer_class = PublicMeasurementHistorySerializer


# ---------------------------------------------------------------------------
# Stack / Weather / Water History Views (online 3m + dynamic 1h rollup)
# ---------------------------------------------------------------------------


class StackHistoryOnlineListAPIView(CategoryHistoryOnlineListAPIView):
    default_category = DeviceCategory.STACK.value
    allowed_categories = frozenset({DeviceCategory.STACK.value})
    serializer_class = PublicMeasurementHistorySerializer


class StackHistoryHourlyListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.STACK.value
    allowed_categories = frozenset({DeviceCategory.STACK.value})
    interval = "1 hour"
    time_add = timedelta(hours=1)
    max_date_range = timedelta(days=366)
    status = DataStatus.PRODUCTION
    serializer_class = PublicMeasurementHistorySerializer


class WeatherHistoryOnlineListAPIView(CategoryHistoryOnlineListAPIView):
    default_category = DeviceCategory.WEATHER.value
    allowed_categories = frozenset({DeviceCategory.WEATHER.value})
    serializer_class = PublicMeasurementHistorySerializer


class WeatherHistoryHourlyListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.WEATHER.value
    allowed_categories = frozenset({DeviceCategory.WEATHER.value})
    interval = "1 hour"
    time_add = timedelta(hours=1)
    max_date_range = timedelta(days=366)
    status = DataStatus.PRODUCTION
    serializer_class = PublicMeasurementHistorySerializer


class WaterHistoryOnlineListAPIView(CategoryHistoryOnlineListAPIView):
    default_category = DeviceCategory.WATER.value
    allowed_categories = frozenset({DeviceCategory.WATER.value})
    serializer_class = PublicMeasurementHistorySerializer


class WaterHistoryHourlyListAPIView(PublicBaseDeviceHistoryAPIView):
    default_category = DeviceCategory.WATER.value
    allowed_categories = frozenset({DeviceCategory.WATER.value})
    interval = "1 hour"
    time_add = timedelta(hours=1)
    max_date_range = timedelta(days=366)
    status = DataStatus.PRODUCTION
    serializer_class = PublicMeasurementHistorySerializer


# ---------------------------------------------------------------------------
# Sub-Device History View (KIT, MULTI_GAS attached to parent station)
# ---------------------------------------------------------------------------


class SubDeviceHistoryOnlineListAPIView(PublicBaseDeviceHistoryAPIView):
    interval = "3 minutes"
    max_date_range = timedelta(days=18)
    status = DataStatus.PRODUCTION
    serializer_class = PublicMeasurementHistorySerializer

    @cached_property
    def device_info(self):
        raw_sub = (self.kwargs.get("sub_type") or "").strip().lower()
        canonical_sub = _SUB_TYPE_ALIASES.get(raw_sub)
        if canonical_sub is None:
            return None
        parent = InfoService.get_device_by_category_slug(
            self.kwargs["category"], self.kwargs["slug"]
        )
        if parent is None:
            return None
        return (
            SubDevice.objects.select_related("parent")
            .filter(parent=parent, device_type=canonical_sub)
            .first()
        )


# ---------------------------------------------------------------------------
# Test / Suspicious History Views (restricted to TEST_DATA_READ / superuser)
# ---------------------------------------------------------------------------


class AirHistoryOnlineTestListAPIView(PublicBaseDeviceHistoryAPIView):
    required_access_level = HistoricalAccessLevel.TEST_DATA_READ
    interval = "3 minutes"
    serializer_class = PublicAirConcentrationSerializer
    max_date_range = timedelta(days=18)
    status = DataStatus.TEST


class AirHistoryOnlineSusListAPIView(PublicBaseDeviceHistoryAPIView):
    required_access_level = HistoricalAccessLevel.TEST_DATA_READ
    interval = "3 minutes"
    serializer_class = PublicAirConcentrationSerializer
    max_date_range = timedelta(days=18)
    status = DataStatus.SUSPICIOUS
