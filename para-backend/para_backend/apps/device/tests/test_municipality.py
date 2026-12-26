from unittest.mock import Mock

import pytest
import requests

from para_backend.apps.device.exceptions import (
    MunicipalityAPIError,
    UnsupportedMunicipalityDevice,
)
from para_backend.apps.device.formatters import MunicipalityFormatter
from para_backend.apps.device.services import MunicipalityForwardingService

SAPA_PAYLOAD = {
    "device_id": 136,
    "pm10": 30,
    "pm25": 15,
    "so2": 10,
    "no2": 20,
    "o3": 25,
    "co": 5,
    "temperature": 22,
    "humidity": 40,
    "created_datetime": "2026-09-17T10:00:00+03:30",
}


def test_municipality_post_success(mocker, settings):
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = "secret"
    settings.SHRZ_MUNICIPALITY_API_URL = "https://municipality.test/api"
    settings.SHRZ_MUNICIPALITY_API_BASE_URL = ""
    settings.SHRZ_MUNICIPALITY_API_TIMEOUT = 10
    settings.SHRZ_MUNICIPALITY_HTTP_METHOD = "POST"
    settings.SHRZ_MUNICIPALITY_VERIFY_SSL = True

    response = Mock()
    response.raise_for_status.return_value = None
    post = mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        return_value=response,
    )

    MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)

    post.assert_called_once()
    args, kwargs = post.call_args
    assert args[0] == "https://municipality.test/api"
    assert kwargs["headers"] == {"Authorization": "Api-Key secret"}
    assert kwargs["timeout"] == 10
    assert kwargs["verify"] is True
    assert kwargs["json"] == {
        "name": 136,
        "pm10": 30,
        "pm25": 15,
        "so2": 10,
        "no2": 20,
        "o3": 25,
        "co": 5,
        "temperature": 22,
        "humidity": 40,
    }


def test_municipality_get_mode_and_base_url(mocker, settings):
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = "secret-get"
    settings.SHRZ_MUNICIPALITY_API_BASE_URL = "https://municipality.test/aqs/"
    settings.SHRZ_MUNICIPALITY_API_URL = "https://unused.test"
    settings.SHRZ_MUNICIPALITY_API_TIMEOUT = 5
    settings.SHRZ_MUNICIPALITY_HTTP_METHOD = "GET"
    settings.SHRZ_MUNICIPALITY_VERIFY_SSL = False

    response = Mock()
    response.raise_for_status.return_value = None
    get = mocker.patch(
        "para_backend.apps.device.services.requests.Session.get",
        return_value=response,
    )

    MunicipalityForwardingService.forward(
        "OSPM",
        {
            "device_id": 7,
            "pm10": 18,
            "pm25": 9,
            "temperature": 21,
            "humidity": 50,
            "created_datetime": "2026-09-17T10:00:00+03:30",
        },
    )

    get.assert_called_once()
    args, kwargs = get.call_args
    assert args[0] == "https://municipality.test/aqs/OSPM/"
    assert kwargs["params"] == {
        "name": 7,
        "pm10": 18,
        "pm25": 9,
        "temperature": 21,
        "humidity": 50,
    }
    assert kwargs["headers"] == {"Authorization": "Api-Key secret-get"}
    assert kwargs["verify"] is False


def test_municipality_400_is_not_retryable(mocker, settings):
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = "secret"
    settings.SHRZ_MUNICIPALITY_API_URL = "https://municipality.test/api"
    settings.SHRZ_MUNICIPALITY_API_BASE_URL = ""
    settings.SHRZ_MUNICIPALITY_HTTP_METHOD = "POST"

    response = Mock()
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=Mock(status_code=400)
    )
    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        return_value=response,
    )

    with pytest.raises(requests.exceptions.HTTPError):
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)


def test_municipality_500_becomes_retryable_error(mocker, settings):
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = "secret"
    settings.SHRZ_MUNICIPALITY_API_URL = "https://municipality.test/api"
    settings.SHRZ_MUNICIPALITY_API_BASE_URL = ""
    settings.SHRZ_MUNICIPALITY_HTTP_METHOD = "POST"

    response = Mock()
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=Mock(status_code=500)
    )
    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        return_value=response,
    )

    with pytest.raises(MunicipalityAPIError) as exc:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)

    assert exc.value.status_code == 500


def test_municipality_network_timeout_becomes_retryable_error(mocker, settings):
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = "secret"
    settings.SHRZ_MUNICIPALITY_API_URL = "https://municipality.test/api"
    settings.SHRZ_MUNICIPALITY_API_BASE_URL = ""
    settings.SHRZ_MUNICIPALITY_HTTP_METHOD = "POST"

    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        side_effect=requests.exceptions.Timeout("connect timed out"),
    )

    with pytest.raises(MunicipalityAPIError):
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)


def test_municipality_unsupported_device_raises():
    with pytest.raises(UnsupportedMunicipalityDevice):
        MunicipalityFormatter.get("KIT")


def test_municipality_formatters_for_esps_and_ospl():
    esps_fmt = MunicipalityFormatter.get("ESPS").format(
        {"device_id": 5, "pm10": 12, "pm25": 6, "temperature": 20, "humidity": 30}
    )
    assert esps_fmt == {
        "name": 5,
        "pm10": 12,
        "pm25": 6,
        "temperature": 20,
        "humidity": 30,
    }

    ospl_fmt = MunicipalityFormatter.get("OSPL").format(
        {
            "device_id": 9,
            "leq": 65.5,
            "spl": 60.0,
            "spl_min": 50.0,
            "spl_max": 75.0,
            "pressure": 1012.0,
            "temperature": 24.0,
            "humidity": 35.0,
        }
    )
    assert ospl_fmt["name"] == 9
    assert ospl_fmt["pm10"] == 65.5
    assert ospl_fmt["no2"] == 1012.0
    assert ospl_fmt["temp"] == 24.0
    assert ospl_fmt["hum"] == 35.0
