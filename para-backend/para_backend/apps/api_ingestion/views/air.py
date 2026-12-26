from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ...device.models import DeviceType
from .base import BaseBatchIngestionAPIView, BaseInsertDataAPIView


class SAPAAPIView(BaseInsertDataAPIView):
    device_code = DeviceType.SAPA.value


class OSPMAPIView(BaseInsertDataAPIView):
    device_code = DeviceType.OSPM.value


class ESPSAPIView(BaseInsertDataAPIView):
    device_code = DeviceType.ESPS.value


class SATAAPIView(BaseInsertDataAPIView):
    device_code = DeviceType.SATA.value


class SATA2APIView(BaseInsertDataAPIView):
    device_code = DeviceType.SATA2.value


class SAPABatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.SAPA.value


class OSPMBatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.OSPM.value


class ESPSBatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.ESPS.value


class SATABatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.SATA.value


class SATA2BatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.SATA2.value


@api_view(["GET", "POST"])
def test_api(request):
    if not (settings.DEBUG or settings.TEST):
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    return Response({"query params": request.GET, "body": request.data})
