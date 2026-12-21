import requests
from rest_framework import status
from rest_framework.exceptions import APIException


class DataDropped(APIException):
    status_code = status.HTTP_202_ACCEPTED
    default_detail = "Data dropped because it arrived before the minimum period."
    default_code = "data_dropped"


class MunicipalityConfigError(Exception):
    """Non-retryable configuration error before contacting the municipality API."""

    def __init__(
        self,
        message,
        *,
        stage="config",
        category="config_error",
        url=None,
        http_method=None,
        alert_immediately=True,
    ):
        super().__init__(message)
        self.stage = stage
        self.category = category
        self.status_code = None
        self.url = url
        self.http_method = http_method
        self.latency_ms = None
        self.response_excerpt = ""
        self.alert_immediately = alert_immediately


class MunicipalityAPIError(Exception):
    """Retryable upstream error (connection, timeout, SSL, 408, 429, 5xx) when forwarding."""

    def __init__(
        self,
        message,
        status_code=None,
        *,
        stage="send",
        category="server_error",
        url=None,
        http_method=None,
        latency_ms=None,
        response_excerpt="",
        alert_immediately=False,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.stage = stage
        self.category = category
        self.url = url
        self.http_method = http_method
        self.latency_ms = latency_ms
        self.response_excerpt = response_excerpt
        self.alert_immediately = alert_immediately


class MunicipalityClientError(requests.exceptions.HTTPError):
    """
    Non-retryable 4xx response from the municipality API (e.g. 400, 401, 403, 404, 422).
    Subclasses ``requests.exceptions.HTTPError`` for full backward compatibility.
    """

    def __init__(
        self,
        message,
        *,
        response=None,
        request=None,
        status_code=None,
        stage="send",
        category="client_error",
        url=None,
        http_method=None,
        latency_ms=None,
        response_excerpt="",
        alert_immediately=True,
    ):
        super().__init__(message, response=response, request=request)
        self.status_code = (
            status_code
            if status_code is not None
            else (response.status_code if response is not None else None)
        )
        self.stage = stage
        self.category = category
        self.url = url
        self.http_method = http_method
        self.latency_ms = latency_ms
        self.response_excerpt = response_excerpt
        self.alert_immediately = alert_immediately


class UnsupportedMunicipalityDevice(Exception):
    """Raised when municipality forwarding is enabled on a device type with no formatter."""


class ContinuousAggregateRefreshBusy(Exception):
    """Raised when another worker already holds the CAGG refresh lock for the same target."""
