from ...device.models import DeviceType
from .base import BaseBatchIngestionAPIView, BaseInsertDataAPIView


class OPSGAAPIView(BaseInsertDataAPIView):
    device_code = DeviceType.OPSGA.value


class OPSGABatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.OPSGA.value
