from django.conf import settings
from django.db import models
from timescale.db.models.expressions import Interval
from timescale.db.models.fields import TimescaleDateTimeField


class TimezoneTimeBucketGapFill(models.Func):
    """
    Timezone-aware wrapper around TimescaleDB's 5-argument ``time_bucket_gapfill``:

        time_bucket_gapfill(bucket_width, ts, timezone, start, finish)

    Passing ``timezone`` (default ``settings.TIME_ZONE``, e.g. ``'Asia/Tehran'``)
    ensures hourly buckets align to ``:00`` local time (not ``:30`` from UTC+03:30)
    and daily buckets align to ``00:00`` local time (not ``03:30`` from UTC midnight).
    """

    function = "time_bucket_gapfill"
    name = "time_bucket_gapfill"

    def __init__(
        self,
        expression,
        interval,
        start,
        end,
        *,
        tz_name: str | None = None,
        **extra,
    ):
        if not isinstance(interval, models.Value):
            interval = Interval(interval)
        tz_value = models.Value(tz_name or settings.TIME_ZONE)
        output_field = TimescaleDateTimeField(interval=interval)
        super().__init__(
            interval,
            expression,
            tz_value,
            start,
            end,
            output_field=output_field,
            **extra,
        )
