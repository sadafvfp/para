from django.urls import path

from .views_panel import (
    PanelSubmissionDetailView,
    PanelSubmissionExportView,
    PanelSubmissionListView,
    PanelSubmissionPDFView,
    PanelSurveySummaryView,
)

urlpatterns = [
    path("summary/", PanelSurveySummaryView.as_view(), name="panel-survey-summary"),
    path("submissions/", PanelSubmissionListView.as_view(), name="panel-survey-submissions"),
    path(
        "submissions/export/",
        PanelSubmissionExportView.as_view(),
        name="panel-survey-submissions-export",
    ),
    path(
        "submissions/<int:pk>/",
        PanelSubmissionDetailView.as_view(),
        name="panel-survey-submission-detail",
    ),
    path(
        "submissions/<int:pk>/pdf/",
        PanelSubmissionPDFView.as_view(),
        name="panel-survey-submission-pdf",
    ),
]
