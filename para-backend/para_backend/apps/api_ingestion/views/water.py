from ...device.models import DeviceType
from .base import BaseBatchIngestionAPIView, BaseInsertDataAPIView


class PHmeterAPIView(BaseInsertDataAPIView):
    device_code = DeviceType.PHMETER.value


class PHmeterBatchAPIView(BaseBatchIngestionAPIView):
    device_code = DeviceType.PHMETER.value
