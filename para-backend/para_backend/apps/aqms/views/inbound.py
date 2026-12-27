"""Superuser Panel REST API views for the AQMS inbound scraping & comparison subsystem."""

from __future__ import annotations

from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
import xlsxwriter

from para_backend.apps.accounts.permissions import IsSuperUser
from para_backend.apps.custom.pagination import StandardResultsSetPagination
from para_backend.apps.custom.serializers.fields import to_persian_string
from para_backend.apps.export.renderer import build_content_disposition
from ..models import (
    AQMSMeasurementGranularity,
    AQMSScrapeLog,
    AQMSStation,
    Measurement12h,
    Measurement24h,
)
from ..selectors import get_latest_measurements_queryset, get_stations_queryset
from ..serializers import (
    AQMSHistoryQuerySerializer,
    AQMSLatestMeasurementSerializer,
    AQMSScrapeLogSerializer,
    AQMSStationSerializer,
    TriggerScrapeSerializer,
)
from ..services import AQMSComparisonService, AQMSImporterService
from ..tasks import scrape_aqms_measurements
from .outbound import _parse_optional_bool, _parse_optional_datetime


def _parse_granularity(request) -> int:
    raw = request.query_params.get("granularity")
    if raw is not None and str(raw).isdigit():
        val = int(raw)
        if val in AQMSMeasurementGranularity.values:
            return val
    return int(AQMSMeasurementGranularity.TWELVE_HOURS)


class AQMSStationListView(generics.ListAPIView):
    """List scraped external AQMS stations with search & company/link filtering."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSStationSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["station_name", "state_name", "station_name_en", "state_name_en", "region_name"]
    ordering_fields = ["state_name", "station_name", "last_seen_at", "is_company_owned"]
    ordering = ["state_name", "station_name"]

    def get_queryset(self):
        qs = get_stations_queryset()
        params = self.request.query_params
        if params.get("state_name"):
            qs = qs.filter(state_name__icontains=params["state_name"].strip())
        is_company = _parse_optional_bool(params.get("is_company_owned"))
        if is_company is not None:
            qs = qs.filter(is_company_owned=is_company)
        linked = _parse_optional_bool(params.get("linked"))
        if linked is True:
            qs = qs.filter(linked_device__isnull=False)
        elif linked is False:
            qs = qs.filter(linked_device__isnull=True)
        is_active = _parse_optional_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        return qs


class AQMSStationDetailView(generics.RetrieveUpdateAPIView):
    """Inspect or update (PUT) an AQMS station (e.g. link internal Device or company flag)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSStationSerializer
    http_method_names = ["get", "put", "head", "options"]

    def get_queryset(self):
        return get_stations_queryset()


class AQMSLatestMeasurementListView(generics.ListAPIView):
    """Fast latest scraped AQMS measurements (12h or 24h) from ``AQMSLatestMeasurement``."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSLatestMeasurementSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["station__station_name", "station__state_name", "station__station_name_en"]
    ordering_fields = ["measured_at", "aqi", "pm25_aqi", "pm10_aqi", "station__state_name"]
    ordering = ["station__state_name", "station__station_name"]

    def get_queryset(self):
        params = self.request.query_params
        return get_latest_measurements_queryset(
            granularity=_parse_granularity(self.request),
            state_name=params.get("state_name"),
            company_owned_only=bool(_parse_optional_bool(params.get("company_only"))),
            linked_only=bool(_parse_optional_bool(params.get("linked_only"))),
        )


class AQMSComparisonLatestView(APIView):
    """
    Side-by-side comparison of latest internal device AQI vs. latest scraped
    AQMS station AQI (12h NowCast or 24h), including per-pollutant deltas.
    """

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        params = request.query_params
        granularity = _parse_granularity(request)
        only_linked = _parse_optional_bool(params.get("only_linked"))
        if only_linked is None:
            only_linked = True
        company_only = bool(_parse_optional_bool(params.get("company_only")))
        aqi_standard = params.get("aqi_standard") or None

        items = AQMSComparisonService.compare_latest(
            granularity=granularity,
            state_name=params.get("state_name"),
            only_linked=only_linked,
            company_owned_only=company_only,
            aqi_standard=aqi_standard,
        )
        return Response(
            {
                "granularity": granularity,
                "count": len(items),
                "results": items,
            },
            status=status.HTTP_200_OK,
        )


class AQMSComparisonHistoryView(APIView):
    """Time-aligned historical comparison between an AQMS station and its linked device."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        query_ser = AQMSHistoryQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)
        q = query_ser.validated_data

        station = get_object_or_404(
            AQMSStation.objects.select_related("linked_device"),
            pk=q["station_id"],
        )
        points = AQMSComparisonService.compare_history(
            station,
            granularity=q["granularity"],
            start_dt=q["start_date"],
            end_dt=q["end_date"],
            aqi_standard=request.query_params.get("aqi_standard") or None,
        )
        return Response(
            {
                "station": AQMSStationSerializer(station).data,
                "granularity": q["granularity"],
                "count": len(points),
                "results": points,
            },
            status=status.HTTP_200_OK,
        )


class AQMSScrapeLogListView(generics.ListAPIView):
    """Paginated inbound scrape execution logs."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSScrapeLogSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [OrderingFilter]
    ordering_fields = ["created_at", "outcome", "records_upserted", "duration_ms"]
    ordering = ["-created_at", "-id"]

    def get_queryset(self):
        qs = AQMSScrapeLog.objects.all()
        params = self.request.query_params
        if params.get("granularity") and str(params["granularity"]).isdigit():
            qs = qs.filter(granularity=int(params["granularity"]))
        if params.get("outcome"):
            qs = qs.filter(outcome=params["outcome"].strip())
        start_dt = _parse_optional_datetime(params.get("start_date"))
        if start_dt is not None:
            qs = qs.filter(created_at__gte=start_dt)
        end_dt = _parse_optional_datetime(params.get("end_date"))
        if end_dt is not None:
            qs = qs.filter(created_at__lte=end_dt)
        return qs


class AQMSTriggerScrapeView(generics.GenericAPIView):
    """Trigger an immediate or historical inbound AQMS scrape."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = TriggerScrapeSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        start_hour = data.get("start_hour")
        end_hour = data.get("end_hour")
        lookback = data.get("lookback_hours")
        force = data.get("force", True)

        if data.get("sync", False):
            res = AQMSImporterService.scrape_all(
                start_hour=start_hour,
                end_hour=end_hour,
                lookback_hours=lookback,
                force=force,
            )
            return Response(res, status=status.HTTP_200_OK)

        scrape_aqms_measurements.delay(
            start_hour_iso=start_hour.isoformat() if start_hour else None,
            end_hour_iso=end_hour.isoformat() if end_hour else None,
            lookback_hours=lookback,
            force=force,
        )
        return Response(
            {"status": "queued"},
            status=status.HTTP_202_ACCEPTED,
        )


class AQMSMeasurementExportView(APIView):
    """Export scraped AQMS 12h or 24h station history as Excel (.xlsx)."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        query_ser = AQMSHistoryQuerySerializer(data=request.query_params)
        query_ser.is_valid(raise_exception=True)
        q = query_ser.validated_data

        station = get_object_or_404(AQMSStation, pk=q["station_id"])
        gran = int(q["granularity"])
        model = (
            Measurement12h
            if gran == int(AQMSMeasurementGranularity.TWELVE_HOURS)
            else Measurement24h
        )
        rows = list(
            model.objects.filter(
                station_id=station.pk,
                created_datetime__gte=q["start_date"],
                created_datetime__lte=q["end_date"],
            ).order_by("created_datetime")
        )

        tz = timezone.get_current_timezone()
        headers = [
            "Persian Date",
            "Datetime",
            "State",
            "Station",
            "PM10 AQI",
            "PM2.5 AQI",
            "SO2 AQI",
            "NO2 AQI",
            "O3 AQI",
            "CO AQI",
            "AQI",
            "Pollutant",
        ]
        buf = BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        ws = wb.add_worksheet(f"aqms_{gran}h")
        header_fmt = wb.add_format({"bold": True, "bg_color": "#0B5345", "font_color": "#FFFFFF"})
        for idx, h in enumerate(headers):
            ws.write(0, idx, h, header_fmt)
            ws.set_column(idx, idx, 20 if idx < 4 else 12)

        for r_idx, row in enumerate(rows, start=1):
            local_dt = timezone.localtime(row.created_datetime, tz)
            values = [
                to_persian_string(local_dt, tz),
                local_dt.strftime("%Y-%m-%d %H:%M:%S"),
                station.state_name,
                station.station_name,
                row.pm10_aqi,
                row.pm25_aqi,
                row.so2_aqi,
                row.no2_aqi,
                row.o3_aqi,
                row.co_aqi,
                row.aqi,
                row.pollutant or "",
            ]
            for c_idx, val in enumerate(values):
                ws.write(r_idx, c_idx, "" if val is None else val)

        ws.freeze_panes(1, 0)
        if rows:
            ws.autofilter(0, 0, len(rows), len(headers) - 1)
        wb.close()

        filename = f"aqms_{gran}h_{station.station_name}.xlsx"
        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = build_content_disposition(filename)
        return response
