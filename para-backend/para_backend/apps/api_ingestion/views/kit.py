from functools import cached_property
from rest_framework.exceptions import ValidationError

from ...device.services import InfoService
from ...device.models import Kit, MultiGas, DeviceType, SubDeviceType
from ..serializers import KitSerializer, MultiGasSerializer
from .base import BaseInsertDataAPIView


class KitAPIView(BaseInsertDataAPIView):
    device_type = "Kit"  # history model name (unchanged)
    sub_device_type = SubDeviceType.KIT  # SubDevice.device_type value
    queryset = Kit.objects.all()
    serializer_class = KitSerializer
    map_dict = {"name": "device_id"}

    def get_parent_device(self):
        parent_device_id = self.get_device_id()
        parent_device_type = self.normalized_data.get("device")
        if isinstance(parent_device_type, (list, tuple)):
            parent_device_type = parent_device_type[0] if parent_device_type else None
        if parent_device_type in (None, ""):
            raise ValidationError({"device": "This query parameter is required."})
        if parent_device_type not in DeviceType.values:
            raise ValidationError({"device": "Unknown device type."})
        return parent_device_id, parent_device_type

    @cached_property
    def device_info(self):
        parent_device_id, parent_device_type = self.get_parent_device()
        return InfoService.get_sub_device(
            parent_device_type=parent_device_type,
            parent_device_id=parent_device_id,
            sub_device_type=self.sub_device_type,
        )


class MultiGasAPIView(KitAPIView):
    device_type = "MultiGas"
    sub_device_type = SubDeviceType.MULTI_GAS
    queryset = MultiGas.objects.all()
    serializer_class = MultiGasSerializer
