from datetime import timedelta
from unittest.mock import Mock

from django.conf import settings
from django.core.cache import cache
from django.db import InterfaceError, OperationalError
from django.utils import timezone
import pytest
import requests

from para_backend.apps.device.exceptions import (
    ContinuousAggregateRefreshBusy,
    MunicipalityAPIError,
    UnsupportedMunicipalityDevice,
)
from para_backend.apps.device.models import DataStatus, OSPM
from para_backend.apps.device.services import HistoryDataService
from para_backend.apps.device.tasks import (
    flush_pending_cagg_refresh,
    forward_reading_to_municipality,
    history_data_store,
    refresh_continuous_aggregates,
)


def test_celery_task_routes_and_reliability_flags():
    routes = settings.CELERY_TASK_ROUTES
    assert (
        routes["para_backend.apps.device.tasks.history_data_store"]["queue"]
        == "ingestion_db"
    )
    assert (
        routes["para_backend.apps.device.tasks.forward_reading_to_municipality"][
            "queue"
        ]
        == "ingestion_ext_api"
    )
    assert (
        routes["para_backend.apps.device.tasks.refresh_continuous_aggregates"]["queue"]
        == "ingestion_cagg"
    )
    assert (
        routes["para_backend.apps.device.tasks.flush_pending_cagg_refresh"]["queue"]
        == "ingestion_cagg"
    )

    for task in (
        history_data_store,
        forward_reading_to_municipality,
        refresh_continuous_aggregates,
        flush_pending_cagg_refresh,
    ):
        assert task.acks_late is True
        assert task.reject_on_worker_lost is True


def test_forward_task_retries_on_municipality_error(mocker):
    mocker.patch(
        "para_backend.apps.device.tasks.MunicipalityForwardingService.forward",
        side_effect=MunicipalityAPIError("timeout", status_code=503),
    )
    retry = mocker.patch.object(
        forward_reading_to_municipality,
        "retry",
        side_effect=RuntimeError("retry-called"),
    )

    with pytest.raises(RuntimeError, match="retry-called"):
        forward_reading_to_municipality.run(
            "SAPA",
            {"device_id": 136, "pm10": 30, "created_datetime": "2026-09-17T10:00:00+03:30"},
        )

    retry.assert_called_once()
    assert retry.call_args.kwargs["countdown"] >= 1


def test_forward_task_skips_unsupported_device_without_retry(mocker):
    mocker.patch(
        "para_backend.apps.device.tasks.MunicipalityForwardingService.forward",
        side_effect=UnsupportedMunicipalityDevice("No formatter"),
    )
    retry = mocker.patch.object(forward_reading_to_municipality, "retry")

    forward_reading_to_municipality.run("KIT", {"parent_device_id": 1})

    retry.assert_not_called()


def test_forward_task_does_not_retry_permanent_4xx(mocker):
    err = requests.exceptions.HTTPError(response=Mock(status_code=400))
    mocker.patch(
        "para_backend.apps.device.tasks.MunicipalityForwardingService.forward",
        side_effect=err,
    )
    retry = mocker.patch.object(forward_reading_to_municipality, "retry")

    with pytest.raises(requests.exceptions.HTTPError):
        forward_reading_to_municipality.run("SAPA", {"device_id": 136})

    retry.assert_not_called()


@pytest.mark.parametrize("db_exc", [OperationalError("db down"), InterfaceError("conn closed")])
def test_history_task_retries_on_transient_db_errors(mocker, db_exc):
    mocker.patch("para_backend.apps.device.tasks.close_old_connections")
    mocker.patch(
        "para_backend.apps.device.tasks.HistoryDataService.store_reading",
        side_effect=db_exc,
    )
    retry = mocker.patch.object(
        history_data_store,
        "retry",
        side_effect=RuntimeError("db-retry"),
    )

    with pytest.raises(RuntimeError, match="db-retry"):
        history_data_store.run(
            "OSPM",
            True,
            DataStatus.PRODUCTION,
            {
                "device_id": 42,
                "pm10": 15.0,
                "pm25": 8.0,
                "temperature": 20.0,
                "humidity": 40.0,
                "created_datetime": "2026-09-17T10:00:00+03:30",
            },
        )

    retry.assert_called_once()
    assert retry.call_args.kwargs["countdown"] >= 1


@pytest.mark.django_db
def test_history_task_persists_reading_to_hypertable():
    ts = timezone.localtime(timezone.now()).replace(microsecond=0)
    history_data_store.run(
        "OSPM",
        False,
        DataStatus.PRODUCTION,
        {
            "device_id": 701,
            "pm10": 21.5,
            "pm25": 9.2,
            "temperature": 23.0,
            "humidity": 41.0,
            "flow": 1.3,
            "error_code": 0,
            "created_datetime": ts.isoformat(),
        },
    )

    row = OSPM.objects.get(device_id=701, created_datetime=ts)
    assert row.pm10 == pytest.approx(21.5)
    assert row.flow == pytest.approx(1.3)
    assert row.error_code == 0
    assert row.status == DataStatus.PRODUCTION
    assert row.is_interpolated is False


def test_cagg_refresh_task_retries_when_busy(mocker):
    mocker.patch("para_backend.apps.device.tasks.close_old_connections")
    mocker.patch(
        "para_backend.apps.device.tasks.ContinuousAggregateService.refresh_for_device",
        side_effect=ContinuousAggregateRefreshBusy("locked"),
    )
    retry = mocker.patch.object(
        refresh_continuous_aggregates,
        "retry",
        side_effect=RuntimeError("cagg-retry"),
    )

    with pytest.raises(RuntimeError, match="cagg-retry"):
        refresh_continuous_aggregates.run(
            "OSPM",
            "2026-09-16T08:00:00+03:30",
            "2026-09-16T10:00:00+03:30",
        )

    retry.assert_called_once()


def test_cagg_refresh_task_ignores_invalid_timestamps(mocker):
    mocker.patch("para_backend.apps.device.tasks.close_old_connections")
    refresh = mocker.patch(
        "para_backend.apps.device.tasks.ContinuousAggregateService.refresh_for_device"
    )
    refresh_continuous_aggregates.run("OSPM", "not-a-timestamp", "also-bad")
    refresh.assert_not_called()


def test_cagg_refresh_task_backfills_air_rolling_even_for_old_batches(mocker):
    mocker.patch("para_backend.apps.device.tasks.close_old_connections")
    refresh = mocker.patch(
        "para_backend.apps.device.tasks.ContinuousAggregateService.refresh_for_device"
    )
    backfill = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.backfill_air_rolling_range"
    )
    sync_type = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_for_device_type"
    )

    old_start = timezone.localtime(timezone.now()) - timedelta(days=20)
    old_end = old_start + timedelta(days=1)
    refresh_continuous_aggregates.run("SAPA", old_start.isoformat(), old_end.isoformat())

    refresh.assert_called_once()
    backfill.assert_called_once_with("SAPA", old_start, old_end)
    sync_type.assert_not_called()


def test_flush_pending_cagg_refresh_triggers_only_when_version_matches(mocker):
    cache.clear()
    win_key = HistoryDataService._cagg_window_key("OSPM", "42")
    old_start = (timezone.localtime(timezone.now()) - timedelta(hours=5)).isoformat()
    old_end = (timezone.localtime(timezone.now()) - timedelta(hours=3)).isoformat()
    cache.set(win_key, {"min_ts": old_start, "max_ts": old_end, "version": 2}, timeout=60)

    trigger = mocker.patch(
        "para_backend.apps.device.tasks.refresh_continuous_aggregates.delay"
    )

    # Stale version must be ignored without clearing cache
    flush_pending_cagg_refresh.run("OSPM", "42", 1)
    trigger.assert_not_called()
    assert cache.get(win_key) is not None

    # Matching version clears cache and dispatches CAGG refresh
    flush_pending_cagg_refresh.run("OSPM", "42", 2)
    trigger.assert_called_once_with("OSPM", old_start, old_end)
    assert cache.get(win_key) is None


def test_cagg_refresh_proceeds_when_cache_add_returns_none_under_ignore_exceptions(mocker):
    from para_backend.apps.device.services import ContinuousAggregateService

    mocker.patch("para_backend.apps.device.services.cache.add", return_value=None)
    mock_cursor = Mock()
    mock_cm = Mock()
    mock_cm.__enter__ = Mock(return_value=mock_cursor)
    mock_cm.__exit__ = Mock(return_value=False)
    mocker.patch(
        "para_backend.apps.device.services.connection.cursor", return_value=mock_cm
    )

    now = timezone.localtime(timezone.now())
    # Must proceed without raising ContinuousAggregateRefreshBusy when Redis returns None
    ContinuousAggregateService.refresh_for_device(
        "OSPM", now - timedelta(hours=3), now - timedelta(hours=1)
    )
    assert mock_cursor.execute.call_count == 4


def test_celery_logging_hijack_disabled():
    assert settings.CELERY_WORKER_HIJACK_ROOT_LOGGER is False
