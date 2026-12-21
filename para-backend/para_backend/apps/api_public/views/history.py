from datetime import timedelta
from functools import cached_property
from functools import lru_cache
from rest_framework.generics import ListAPIView
from django.apps import apps
from django.db import models

from para_backend.apps.device.permissions import DeviceIsActive, HasDeviceAccess
from rest_framework.permissions import IsAuthenticated
from para_backend.apps.device.services import InfoService
from para_backend.apps.custom.pagination import LargeResultsSetPagination
from para_backend.apps.device.filters import BucketOrderingFilter
from para_backend.apps.device.models import AirNowCast, AirRolling24h, DataStatus
from ..serializers.history import (
    PublicAirAQISerializer,
    PublicAirConcentrationSerializer,
    QueryParamSerializer,
)

NUMERIC = (models.FloatField, models.IntegerField, models.DecimalField)


@lru_cache(maxsize=None)
def get_model_field_info(model, ignore_fields):
    """ignore_fields must be a frozenset so it's hashable."""
    fields = model._meta.fields
    names = {f.name for f in fields}
    measurements = (
        frozenset(f.name for f in fields if isinstance(f, NUMERIC)) - ignore_fields
    )
    return names, measurements


class PublicBaseAirDeviceListAPIView(ListAPIView):
    ignore_fields = {
        "id",
        "pk",
        "created_datetime",
        "device_id",
        "status",
        "is_interpolated",
        "pm10_count",
        "pm25_count",
    }
    permission_classes = [DeviceIsActive, IsAuthenticated, HasDeviceAccess]
    pagination_class = LargeResultsSetPagination
    # permission_classes = [DeviceIsActive, HasDeviceAccess]
    # authentication_classes = []
    model = None
    interval = None
    status = None
    datetime_field = "created_datetime"
    model_name_granularity = ""
    filter_backends = [BucketOrderingFilter]

    @cached_property
    def device_info(self):
        category = self.kwargs["category"]
        slug = self.kwargs["slug"]
        return InfoService.get_device_by_category_slug(category, slug)

    @cached_property
    def get_model(self):
        if self.model:
            return self.model
        device_type = self.device_info.device_type
        return apps.get_model("device", f"{device_type}{self.model_name_granularity}")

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

    def get_queryset(self):
        filters = self.get_query_params()
        names, _ = self._field_info

        qs = self.get_model.timescale.time_bucket_gapfill(
            self.datetime_field,
            self.interval,
            start=filters["start_date"],
            end=filters["end_date"],
        ).filter(
            device_id=self.device_info.device_id,
            **{
                f"{self.datetime_field}__range": [
                    filters["start_date"],
                    filters["end_date"],
                ]
            },
        )

        if "device_type" in names:
            qs = qs.filter(device_type=self.device_info.device_type)

        if "status" in names:
            qs = qs.filter(status=self.status)

        annotations = {}
        for f in self.measurement_fields:
            if f.endswith("_min"):
                annotations[f] = models.Min(f)
            elif f.endswith("_max"):
                annotations[f] = models.Max(f)
            else:
                annotations[f] = models.Avg(f)
        return qs.annotate(**annotations)


class AirHistoryOnlineListAPIView(PublicBaseAirDeviceListAPIView):
    interval = "3 minutes"
    serializer_class = PublicAirConcentrationSerializer
    max_date_range = timedelta(days=18)
    status = DataStatus.PRODUCTION


class AirHistoryHourlyListAPIView(AirHistoryOnlineListAPIView):
    interval = "1 hour"
    time_add = timedelta(hours=1)
    datetime_field = "created_datetime"
    max_date_range = timedelta(days=366)
    model_name_granularity = "Hourly"
    serializer_class = PublicAirConcentrationSerializer


class AirHistoryDailyListAPIView(AirHistoryOnlineListAPIView):
    interval = "1 day"
    time_add = timedelta(days=1, hours=11)
    datetime_field = "created_datetime"
    model_name_granularity = "Daily"
    max_date_range = timedelta(days=22 * 366)
    serializer_class = PublicAirAQISerializer


class AirHistoryNowCastListAPIView(PublicBaseAirDeviceListAPIView):
    model = AirNowCast
    interval = "1 hour"
    time_add = timedelta(hours=1)
    datetime_field = "created_datetime"
    max_date_range = timedelta(days=366)
    serializer_class = PublicAirAQISerializer


class AirHistoryRolling24hListAPIView(PublicBaseAirDeviceListAPIView):
    model = AirRolling24h
    interval = "1 hour"
    time_add = timedelta(hours=1)
    datetime_field = "created_datetime"
    max_date_range = timedelta(days=366)
    serializer_class = PublicAirAQISerializer


# Test


class AirHistoryOnlineTestListAPIView(PublicBaseAirDeviceListAPIView):
    interval = "3 minutes"
    serializer_class = PublicAirConcentrationSerializer
    max_date_range = timedelta(days=18)
    status = DataStatus.TEST


class AirHistoryOnlineSusListAPIView(PublicBaseAirDeviceListAPIView):
    interval = "3 minutes"
    serializer_class = PublicAirConcentrationSerializer
    max_date_range = timedelta(days=18)
    status = DataStatus.SUSPICIOUS
