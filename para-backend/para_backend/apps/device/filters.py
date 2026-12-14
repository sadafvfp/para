from django_filters import rest_framework as filters
from datetime import timedelta
from django.db.models import Avg, Max, Min, TextChoices
from django.core.exceptions import ValidationError
from django.db.models import F
from rest_framework.exceptions import ParseError
from rest_framework.filters import BaseFilterBackend


class BaseDeviceFilter(filters.FilterSet):
    start_date = filters.DateTimeFilter("created_datetime", "gte")
    end_date = filters.DateTimeFilter("created_datetime", "lte")


AGGREGATES = {
    "avg": Avg,
    "min": Min,
    "max": Max,
}


class GranularityChoices(TextChoices):
    THREE_MINUTES = "3m", "3 minutes"
    FIFTEEN_MINUTES = "15m", "15 minutes"
    THIRTY_MINUTES = "30m", "30 minutes"
    HOURLY = "1h", "1 hour"
    DAILY = "1d", "1 day"


class ThreeMinutesFilter(BaseDeviceFilter):
    MAX_PERIOD = timedelta(days=31)

    aggregation = filters.ChoiceFilter(choices=AGGREGATES)
    granularity = filters.ChoiceFilter(choices=GranularityChoices.choices)

    def clean(self):
        cleaned_data = super().clean()

        start = cleaned_data.get("start_date")
        end = cleaned_data.get("end_date")

        if start and end:
            if end - start > self.MAX_PERIOD:
                raise ValidationError("The maximum allowed period is 31 days.")

        return cleaned_data


class BucketOrderingFilter(BaseFilterBackend):
    param = "ordering"
    default = "-created_datetime"
    aliases = {"created_datetime": "bucket"}

    def filter_queryset(self, request, queryset, view):
        raw = request.query_params.get(self.param, self.default).strip()
        desc = raw.startswith("-")
        name = raw[1:] if desc else raw

        column = self.aliases.get(name)
        if column is None:
            if name not in view.measurement_fields:
                allowed = sorted(view.measurement_fields | self.aliases.keys())
                raise ParseError(
                    f"Invalid ordering. Allowed: {', '.join(allowed)} (prefix with - for descending)."
                )
            column = name

        expr = (
            F(column).desc(nulls_last=True) if desc else F(column).asc(nulls_last=True)
        )
        if column == "bucket":
            return queryset.order_by(expr)
        return queryset.order_by(expr, "-bucket")
