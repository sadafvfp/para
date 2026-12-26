from rest_framework.permissions import SAFE_METHODS, BasePermission

from .access_control import StationAccessService
from .models import DeviceStatus, HistoricalAccessLevel, SubDevice


class HasDeviceAccess(BasePermission):
    """
    Enforces historical-data station access via ``StationAccessService``.

    Views may override ``required_access_level`` (defaults to
    ``HistoricalAccessLevel.HISTORY_READ``).
    """

    def has_permission(self, request, view):
        device_info = getattr(view, "device_info", None)
        if device_info is None:
            return False
        level = getattr(
            view,
            "required_access_level",
            HistoricalAccessLevel.HISTORY_READ,
        )
        return StationAccessService.can_access_device(
            request.user,
            device_info,
            level=level,
        )


class DeviceIsActive(BasePermission):
    def has_permission(self, request, view):
        device_info = getattr(view, "device_info", None)
        if device_info is None:
            return False
        if device_info.status == DeviceStatus.DEACTIVATED:
            return False
        if isinstance(device_info, SubDevice):
            return device_info.parent.status != DeviceStatus.DEACTIVATED
        return True


class IsSuperuserOrAuthenticatedReadOnly(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if request.method in SAFE_METHODS:
            return True
        return bool(user.is_superuser)
