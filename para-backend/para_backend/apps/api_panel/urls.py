from django.urls import path

from .views import (
    PanelDeviceDetailView,
    PanelDeviceExportView,
    PanelDeviceListCreateView,
    PanelDeviceMetadataView,
    PanelLatestDataDetailView,
    PanelLatestDataListView,
    PanelLatestDataResyncView,
    PanelMeasurementDetailView,
    PanelMeasurementListCreateView,
    PanelMunicipalityAlertConfigView,
    PanelMunicipalityIncidentDetailView,
    PanelMunicipalityIncidentListView,
    PanelMunicipalityIncidentMuteView,
    PanelMunicipalityIncidentResolveView,
    PanelOfflineAlertConfigView,
    PanelOfflineEventAcknowledgeView,
    PanelOfflineEventBulkAcknowledgeView,
    PanelOfflineEventDetailView,
    PanelOfflineEventListView,
    PanelOfflineExportView,
    PanelOfflineNotificationsView,
    PanelOfflineReconcileView,
    PanelOfflineScanView,
    PanelPeriodicTaskListView,
    PanelPeriodicTaskToggleView,
    PanelSubDeviceDetailView,
    PanelSubDeviceListCreateView,
)

urlpatterns = [
    # Devices & Sub-Devices
    path("devices/metadata/", PanelDeviceMetadataView.as_view(), name="panel-device-metadata"),
    path("devices/export/", PanelDeviceExportView.as_view(), name="panel-device-export"),
    path("devices/", PanelDeviceListCreateView.as_view(), name="panel-device-list"),
    path("devices/<int:pk>/", PanelDeviceDetailView.as_view(), name="panel-device-detail"),
    path("sub-devices/", PanelSubDeviceListCreateView.as_view(), name="panel-subdevice-list"),
    path(
        "sub-devices/<int:pk>/",
        PanelSubDeviceDetailView.as_view(),
        name="panel-subdevice-detail",
    ),
    # Raw Measurement Inspection & Moderation (all 11 types, prod/test/sus)
    path(
        "measurements/<str:device_type>/<int:device_id>/",
        PanelMeasurementListCreateView.as_view(),
        name="panel-measurement-list",
    ),
    path(
        "measurements/<str:device_type>/<int:device_id>/<str:created_datetime>/",
        PanelMeasurementDetailView.as_view(),
        name="panel-measurement-detail",
    ),
    # Offline Device Monitoring & Alerts
    path("offline/config/", PanelOfflineAlertConfigView.as_view(), name="panel-offline-config"),
    path(
        "offline/notifications/",
        PanelOfflineNotificationsView.as_view(),
        name="panel-offline-notifications",
    ),
    path("offline/scan/", PanelOfflineScanView.as_view(), name="panel-offline-scan"),
    path(
        "offline/reconcile/",
        PanelOfflineReconcileView.as_view(),
        name="panel-offline-reconcile",
    ),
    path(
        "offline/events/export/",
        PanelOfflineExportView.as_view(),
        name="panel-offline-export",
    ),
    path(
        "offline/events/acknowledge-bulk/",
        PanelOfflineEventBulkAcknowledgeView.as_view(),
        name="panel-offline-ack-bulk",
    ),
    path("offline/events/", PanelOfflineEventListView.as_view(), name="panel-offline-list"),
    path(
        "offline/events/<int:pk>/",
        PanelOfflineEventDetailView.as_view(),
        name="panel-offline-detail",
    ),
    path(
        "offline/events/<int:pk>/acknowledge/",
        PanelOfflineEventAcknowledgeView.as_view(),
        name="panel-offline-ack",
    ),
    # Shiraz Municipality Forwarding Alerts
    path(
        "municipality-alerts/config/",
        PanelMunicipalityAlertConfigView.as_view(),
        name="panel-muni-alert-config",
    ),
    path(
        "municipality-alerts/incidents/",
        PanelMunicipalityIncidentListView.as_view(),
        name="panel-muni-incident-list",
    ),
    path(
        "municipality-alerts/incidents/<int:pk>/",
        PanelMunicipalityIncidentDetailView.as_view(),
        name="panel-muni-incident-detail",
    ),
    path(
        "municipality-alerts/incidents/<int:pk>/resolve/",
        PanelMunicipalityIncidentResolveView.as_view(),
        name="panel-muni-incident-resolve",
    ),
    path(
        "municipality-alerts/incidents/<int:pk>/mute/",
        PanelMunicipalityIncidentMuteView.as_view(mute_value=True),
        name="panel-muni-incident-mute",
    ),
    path(
        "municipality-alerts/incidents/<int:pk>/unmute/",
        PanelMunicipalityIncidentMuteView.as_view(mute_value=False),
        name="panel-muni-incident-unmute",
    ),
    # LatestData Cache Inspection & Resync
    path("latest-data/", PanelLatestDataListView.as_view(), name="panel-latest-data-list"),
    path(
        "latest-data/resync/",
        PanelLatestDataResyncView.as_view(),
        name="panel-latest-data-resync",
    ),
    path(
        "latest-data/<int:pk>/",
        PanelLatestDataDetailView.as_view(),
        name="panel-latest-data-detail",
    ),
    # Ops / Beat Schedules
    path("ops/schedules/", PanelPeriodicTaskListView.as_view(), name="panel-ops-schedules"),
    path(
        "ops/schedules/<int:pk>/",
        PanelPeriodicTaskToggleView.as_view(),
        name="panel-ops-schedule-detail",
    ),
]
