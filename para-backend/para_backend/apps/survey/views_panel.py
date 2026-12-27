from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from rest_framework import generics, status
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from para_backend.apps.accounts.permissions import IsSuperUser
from para_backend.apps.custom.pagination import StandardResultsSetPagination
from para_backend.apps.device.utils import ensure_aware_datetime
from para_backend.apps.export.renderer import FastXLSXRenderer
from .models import Submission
from .serializers import (
    PanelSubmissionDetailSerializer,
    PanelSubmissionExcelSerializer,
    PanelSubmissionListSerializer,
)
from .services import (
    SurveyPDFEngineUnavailable,
    build_pdf_content_disposition,
    get_survey_summary,
    render_submission_pdf,
)


def _filter_submissions_queryset(request):
    qs = Submission.objects.prefetch_related("devices")
    params = request.query_params
    if params.get("state"):
        qs = qs.filter(state=params["state"].strip())
    if params.get("s2_q2") and str(params["s2_q2"]).isdigit():
        qs = qs.filter(s2_q2=int(params["s2_q2"]))
    if params.get("s4_q2") and str(params["s4_q2"]).isdigit():
        qs = qs.filter(s4_q2=int(params["s4_q2"]))
    if params.get("start_date"):
        dt = parse_datetime(params["start_date"].strip())
        if dt is not None:
            qs = qs.filter(created_at__gte=ensure_aware_datetime(dt))
    if params.get("end_date"):
        dt = parse_datetime(params["end_date"].strip())
        if dt is not None:
            qs = qs.filter(created_at__lte=ensure_aware_datetime(dt))
    return qs


class PanelSurveySummaryView(APIView):
    """Aggregate analytics for survey submissions (counts by state, question, devices)."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        return Response(get_survey_summary(), status=status.HTTP_200_OK)


class PanelSubmissionListView(generics.ListAPIView):
    """Paginated staff management list of survey submissions."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelSubmissionListSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = [
        "first_name",
        "last_name",
        "center_name",
        "email",
        "phone_number",
        "job_position",
        "state",
    ]
    ordering_fields = ["id", "created_at", "state", "center_name", "s2_q2", "s4_q2"]
    ordering = ["-created_at", "-id"]

    def get_queryset(self):
        return _filter_submissions_queryset(self.request)


class PanelSubmissionDetailView(generics.RetrieveDestroyAPIView):
    """Inspect a full survey submission (including device inventory) or delete it."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelSubmissionDetailSerializer
    http_method_names = ["get", "delete", "head", "options"]

    def get_queryset(self):
        return Submission.objects.prefetch_related("devices")


class PanelSubmissionPDFView(APIView):
    """Download a formatted Persian A4 PDF for a single survey submission."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, pk: int, *args, **kwargs):
        submission = get_object_or_404(
            Submission.objects.prefetch_related("devices"), pk=pk
        )
        try:
            pdf_bytes = render_submission_pdf(submission)
        except SurveyPDFEngineUnavailable as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = build_pdf_content_disposition(submission)
        return response


class PanelSubmissionExportView(generics.ListAPIView):
    """Export filtered survey submissions to Excel (.xlsx)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelSubmissionExcelSerializer
    renderer_classes = (FastXLSXRenderer,)
    pagination_class = None
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = [
        "first_name",
        "last_name",
        "center_name",
        "email",
        "phone_number",
        "state",
    ]
    ordering = ["-created_at", "-id"]
    excel_style = {
        "rtl": True,
        "header": {"bg_color": "#1F4E78"},
        "body": {"border": 1, "font_name": "Vazirmatn", "font_size": 10},
        "default_width": 20,
    }

    def get_filename(self) -> str:
        return "survey_submissions.xlsx"

    def get_queryset(self):
        return _filter_submissions_queryset(self.request)
