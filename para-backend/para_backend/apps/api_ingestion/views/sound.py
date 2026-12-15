from ...device.models import DeviceType
from .base import BaseBatchIngestionAPIView, BaseInsertDataAPIView


class OSPLAPIView(BaseInsertDataAPIView):
    device_code = DeviceType.OSPL.value


class OSPLC1APIView(BaseInsertDataAPIView):
    device_code = DeviceType.OSPLC1.value


class OSPLBatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.OSPL.value


class OSPLC1BatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.OSPLC1.value
