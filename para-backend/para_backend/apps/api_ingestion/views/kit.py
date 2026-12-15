from ...device.models import SubDeviceType
from .base import BaseBatchIngestionAPIView, BaseInsertDataAPIView


class KitAPIView(BaseInsertDataAPIView):
    device_code = SubDeviceType.KIT.value


class MultiGasAPIView(BaseInsertDataAPIView):
    device_code = SubDeviceType.MULTI_GAS.value


class KitBatchAPIView(BaseBatchIngestionAPIView):
    device_code = SubDeviceType.KIT.value


class MultiGasBatchAPIView(BaseBatchIngestionAPIView):
    device_code = SubDeviceType.MULTI_GAS.value
