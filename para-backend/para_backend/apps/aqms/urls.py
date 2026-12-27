from django.urls import path

from .views import (
    AQMSAssignmentHistoryListView,
    AQMSAuthLogListView,
    AQMSBackfillConnectionView,
    AQMSComparisonHistoryView,
    AQMSComparisonLatestView,
    AQMSConfigView,
    AQMSCredentialDetailView,
    AQMSCredentialListCreateView,
    AQMSCredentialTestAuthView,
    AQMSDeviceConnectionDetailView,
    AQMSDeviceConnectionListCreateView,
    AQMSLatestMeasurementListView,
    AQMSMeasurementExportView,
    AQMSOutboundSummaryView,
    AQMSPendingHourDetailView,
    AQMSPendingHourListView,
    AQMSReassignCredentialView,
    AQMSRetryPendingConnectionView,
    AQMSScrapeLogListView,
    AQMSStationDetailView,
    AQMSStationListView,
    AQMSSubmissionLogListView,
    AQMSTriggerScrapeView,
)

urlpatterns = [
    # Overview & singleton config
    path("summary/", AQMSOutboundSummaryView.as_view(), name="aqms-summary"),
    path("config/", AQMSConfigView.as_view(), name="aqms-config"),
    # Outbound: Credentials
    path(
        "credentials/",
        AQMSCredentialListCreateView.as_view(),
        name="aqms-credential-list",
    ),
    path(
        "credentials/<int:pk>/",
        AQMSCredentialDetailView.as_view(),
        name="aqms-credential-detail",
    ),
    path(
        "credentials/<int:pk>/test-auth/",
        AQMSCredentialTestAuthView.as_view(),
        name="aqms-credential-test-auth",
    ),
    # Outbound: Device Connections & Reassignment / Backfill / Retry
    path(
        "connections/",
        AQMSDeviceConnectionListCreateView.as_view(),
        name="aqms-connection-list",
    ),
    path(
        "connections/<int:pk>/",
        AQMSDeviceConnectionDetailView.as_view(),
        name="aqms-connection-detail",
    ),
    path(
        "connections/<int:pk>/reassign-credential/",
        AQMSReassignCredentialView.as_view(),
        name="aqms-connection-reassign",
    ),
    path(
        "connections/<int:pk>/assignment-history/",
        AQMSAssignmentHistoryListView.as_view(),
        name="aqms-connection-assignment-history",
    ),
    path(
        "connections/<int:pk>/backfill/",
        AQMSBackfillConnectionView.as_view(),
        name="aqms-connection-backfill",
    ),
    path(
        "connections/<int:pk>/retry-pending/",
        AQMSRetryPendingConnectionView.as_view(),
        name="aqms-connection-retry-pending",
    ),
    # Outbound: Pending queue & logs
    path(
        "pending-hours/",
        AQMSPendingHourListView.as_view(),
        name="aqms-pending-hour-list",
    ),
    path(
        "pending-hours/<int:pk>/",
        AQMSPendingHourDetailView.as_view(),
        name="aqms-pending-hour-detail",
    ),
    path("logs/auth/", AQMSAuthLogListView.as_view(), name="aqms-auth-log-list"),
    path(
        "logs/submissions/",
        AQMSSubmissionLogListView.as_view(),
        name="aqms-submission-log-list",
    ),
    # Inbound: Stations, latest measurements, comparison, scrape logs & trigger
    path("stations/", AQMSStationListView.as_view(), name="aqms-station-list"),
    path(
        "stations/<int:pk>/",
        AQMSStationDetailView.as_view(),
        name="aqms-station-detail",
    ),
    path(
        "measurements/latest/",
        AQMSLatestMeasurementListView.as_view(),
        name="aqms-measurement-latest",
    ),
    path(
        "measurements/comparison/",
        AQMSComparisonLatestView.as_view(),
        name="aqms-measurement-comparison",
    ),
    path(
        "measurements/history/",
        AQMSComparisonHistoryView.as_view(),
        name="aqms-measurement-history",
    ),
    path(
        "measurements/export/",
        AQMSMeasurementExportView.as_view(),
        name="aqms-measurement-export",
    ),
    path("logs/scrapes/", AQMSScrapeLogListView.as_view(), name="aqms-scrape-log-list"),
    path("scrape/trigger/", AQMSTriggerScrapeView.as_view(), name="aqms-scrape-trigger"),
]
