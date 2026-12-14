from rest_framework.permissions import BasePermission
from datetime import datetime, timedelta
from django.conf import settings
from ..device.models import DeviceStatus, Device
from ..device.services import InfoService, LatestDataService


class HasDeviceAccess(BasePermission):
    def has_permission(self, request, view):
        device_id = view.device_info.id
        return Device.user.through.objects.filter(
            device_id=device_id, user_id=request.user.id
        ).exists()


class DeviceIsActive(BasePermission):
    def has_permission(self, request, view):
        device_info = view.device_info
        # if device_info.status != DeviceStatus.DEACTIVATED:
        #     print("active")
        # else:
        #     print("deactive")
        return (
            device_info is not None and device_info.status != DeviceStatus.DEACTIVATED
        )
