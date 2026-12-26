from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, Permission
from django.utils.translation import gettext_lazy as _

from para_backend.apps.device.models import StationAccessGrant
from .models import AuditLog, User


class StationAccessGrantInline(admin.TabularInline):
    model = StationAccessGrant
    fk_name = "user"
    extra = 0
    fields = ("scope", "category", "device", "sub_device", "access_level", "expires_at", "notes")
    raw_id_fields = ("device", "sub_device")


class GroupStationAccessGrantInline(admin.TabularInline):
    model = StationAccessGrant
    fk_name = "group"
    extra = 0
    fields = ("scope", "category", "device", "sub_device", "access_level", "expires_at", "notes")
    raw_id_fields = ("device", "sub_device")


if Group in admin.site._registry:
    admin.site.unregister(Group)


@admin.register(Group)
class CustomGroupAdmin(BaseGroupAdmin):
    inlines = (GroupStationAccessGrantInline,)

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for obj in formset.deleted_objects:
            obj.delete()
        for inst in instances:
            if isinstance(inst, StationAccessGrant) and not inst.granted_by_id:
                inst.granted_by = request.user
            inst.save()
        formset.save_m2m()


@admin.register(User)
class CustomUserAdmin(BaseUserAdmin):
    list_display = (
        "username",
        "mobile_number",
        "email",
        "first_name",
        "last_name",
        "is_active",
        "is_staff",
        "is_superuser",
        "date_joined",
    )
    search_fields = ("username", "mobile_number", "email", "first_name", "last_name")
    readonly_fields = ("uuid", "last_login", "date_joined")
    inlines = (StationAccessGrantInline,)
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            _("Contact & Identity"),
            {"fields": ("uuid", "mobile_number", "is_mobile_verified")},
        ),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        (
            _("Contact & Identity"),
            {"fields": ("mobile_number", "first_name", "last_name", "email")},
        ),
    )

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for obj in formset.deleted_objects:
            obj.delete()
        for inst in instances:
            if isinstance(inst, StationAccessGrant) and not inst.granted_by_id:
                inst.granted_by = request.user
            inst.save()
        formset.save_m2m()


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "user", "action", "model_name", "object_id")
    list_filter = ("action", "model_name")
    search_fields = ("user__username", "model_name", "object_id")
    readonly_fields = ("user", "action", "model_name", "object_id", "changes", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ("name", "codename", "content_type")
    list_filter = ("content_type",)
    search_fields = ("name", "codename")
