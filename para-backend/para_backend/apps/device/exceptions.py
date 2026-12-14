from rest_framework.exceptions import APIException
from rest_framework import status


class DataDropped(APIException):
    status_code = status.HTTP_202_ACCEPTED
    default_detail = "Data dropped because it arrived before the minimum period."
    default_code = "data_dropped"


class MunicipalityAPIError(Exception):
    """Raised when the municipality forwarding call fails in a retryable way
    (network error, timeout, 5xx). Non-retryable 4xx responses should NOT
    raise this — see MunicipalityForwardingService.forward below."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code
