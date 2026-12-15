from rest_framework.permissions import BasePermission

from .models import Device, DeviceStatus, SubDevice


class HasDeviceAccess(BasePermission):
    def has_permission(self, request, view):
        device_info = view.device_info
        if device_info is None:
            return False
        if isinstance(device_info, SubDevice):
            return (
                SubDevice.user.through.objects.filter(
                    subdevice_id=device_info.id, user_id=request.user.id
                ).exists()
                or Device.user.through.objects.filter(
                    device_id=device_info.parent_id, user_id=request.user.id
                ).exists()
            )
        return Device.user.through.objects.filter(
            device_id=device_info.id, user_id=request.user.id
        ).exists()


class DeviceIsActive(BasePermission):
    def has_permission(self, request, view):
        device_info = view.device_info
        if device_info is None:
            return False
        if device_info.status == DeviceStatus.DEACTIVATED:
            return False
        if isinstance(device_info, SubDevice):
            return device_info.parent.status != DeviceStatus.DEACTIVATED
        return True
