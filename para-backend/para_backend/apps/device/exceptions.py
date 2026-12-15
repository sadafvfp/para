from rest_framework import status
from rest_framework.exceptions import APIException


class DataDropped(APIException):
    status_code = status.HTTP_202_ACCEPTED
    default_detail = "Data dropped because it arrived before the minimum period."
    default_code = "data_dropped"


class MunicipalityAPIError(Exception):
    """Retryable upstream error (network error, timeout, 5xx) when forwarding to municipality."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


class UnsupportedMunicipalityDevice(Exception):
    """Raised when municipality forwarding is enabled on a device type with no formatter."""


class ContinuousAggregateRefreshBusy(Exception):
    """Raised when another worker already holds the CAGG refresh lock for the same target."""
