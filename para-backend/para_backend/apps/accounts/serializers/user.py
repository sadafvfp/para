from datetime import timedelta

from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from para_backend.apps.custom.serializers.fields import (
    PersianDateTimeField,
    UsernameField,
)
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    AccessScope,
    Device,
    DeviceCategory,
    HistoricalAccessLevel,
    SubDevice,
)
from ..credentials import (
    DEFAULT_GENERATED_PASSWORD_LENGTH,
    MAX_GENERATED_PASSWORD_LENGTH,
    PasswordGeneratorService,
    UsernameSuggestionService,
)
from ..services import UserService
from .fields import UserUniqueMobileNumberField, UserUniqueUsernameField

User = get_user_model()


def _raise_integrity_as_drf_validation_error(exc: IntegrityError):
    message = str(exc).lower()
    if "unique_user_username_ci" in message or "username" in message:
        raise ValidationError({"username": [_("این نام کاربری قبلا استفاده شده")]})
    if "mobile_number" in message:
        raise ValidationError(
            {"mobile_number": [_("The mobile number is already taken.")]}
        )
    if "email" in message:
        raise ValidationError({"email": [_("The email is already taken.")]})
    raise exc


class CustomResponseSerializer(serializers.Serializer):
    is_superuser = serializers.BooleanField(
        source="user.is_superuser",
        read_only=True,
    )
    username = serializers.CharField(
        source="user.username",
        read_only=True,
    )


class ProfileSerializer(serializers.ModelSerializer):
    """A user can read their profile and change only their username."""

    username = UserUniqueUsernameField()

    class Meta:
        model = User
        fields = ("uuid", "username", "is_superuser")
        read_only_fields = ("uuid", "is_superuser")

    def update(self, instance, validated_data):
        instance.username = validated_data["username"]
        try:
            instance.save(update_fields=["username"])
        except IntegrityError as exc:
            _raise_integrity_as_drf_validation_error(exc)
        return instance


class UserAccessInputSerializer(serializers.Serializer):
    """
    Structured payload for assigning or replacing a user's historical-data
    station access without loading or enumerating thousands of devices.
    """

    access_level = serializers.ChoiceField(
        choices=HistoricalAccessLevel.choices,
        default=HistoricalAccessLevel.HISTORY_READ,
        required=False,
    )
    all_stations = serializers.BooleanField(default=False, required=False)
    categories = serializers.ListField(
        child=serializers.ChoiceField(choices=DeviceCategory.choices),
        required=False,
        default=list,
    )
    device_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    sub_device_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    group_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_null=True,
        default=None,
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True, default=None)

    def validate_device_ids(self, value):
        unique_ids = sorted(set(value))
        if not unique_ids:
            return []
        found = set(
            Device.objects.filter(pk__in=unique_ids).values_list("pk", flat=True)
        )
        missing = sorted(set(unique_ids) - found)
        if missing:
            raise serializers.ValidationError(
                _(f"Unknown device ID(s): {missing}")
            )
        return unique_ids

    def validate_sub_device_ids(self, value):
        unique_ids = sorted(set(value))
        if not unique_ids:
            return []
        found = set(
            SubDevice.objects.filter(pk__in=unique_ids).values_list("pk", flat=True)
        )
        missing = sorted(set(unique_ids) - found)
        if missing:
            raise serializers.ValidationError(
                _(f"Unknown sub-device ID(s): {missing}")
            )
        return unique_ids

    def validate_group_ids(self, value):
        if value is None:
            return None
        unique_ids = sorted(set(value))
        if not unique_ids:
            return []
        found = set(
            Group.objects.filter(pk__in=unique_ids).values_list("pk", flat=True)
        )
        missing = sorted(set(unique_ids) - found)
        if missing:
            raise serializers.ValidationError(
                _(f"Unknown group ID(s): {missing}")
            )
        return unique_ids


class StationAccessGrantCreateSerializer(serializers.Serializer):
    """Adds a single historical-data access grant to a user."""

    scope = serializers.ChoiceField(choices=AccessScope.choices)
    category = serializers.ChoiceField(
        choices=DeviceCategory.choices,
        required=False,
        allow_null=True,
        default=None,
    )
    device_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    sub_device_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    access_level = serializers.ChoiceField(
        choices=HistoricalAccessLevel.choices,
        default=HistoricalAccessLevel.HISTORY_READ,
        required=False,
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    notes = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )

    def validate(self, attrs):
        scope = attrs["scope"]
        category = attrs.get("category")
        device_id = attrs.get("device_id")
        sub_device_id = attrs.get("sub_device_id")

        if scope == AccessScope.ALL:
            if category is not None or device_id is not None or sub_device_id is not None:
                raise serializers.ValidationError(
                    _("Scope 'all' must not include category, device_id, or sub_device_id.")
                )
        elif scope == AccessScope.CATEGORY:
            if not category or device_id is not None or sub_device_id is not None:
                raise serializers.ValidationError(
                    {"category": _("Scope 'category' requires 'category' only.")}
                )
        elif scope == AccessScope.DEVICE:
            if device_id is None or category is not None or sub_device_id is not None:
                raise serializers.ValidationError(
                    {"device_id": _("Scope 'device' requires 'device_id' only.")}
                )
            device = Device.objects.filter(pk=device_id).first()
            if device is None:
                raise serializers.ValidationError(
                    {"device_id": _("Device not found.")}
                )
            attrs["device"] = device
        elif scope == AccessScope.SUB_DEVICE:
            if sub_device_id is None or category is not None or device_id is not None:
                raise serializers.ValidationError(
                    {
                        "sub_device_id": _(
                            "Scope 'sub_device' requires 'sub_device_id' only."
                        )
                    }
                )
            sub_device = SubDevice.objects.filter(pk=sub_device_id).first()
            if sub_device is None:
                raise serializers.ValidationError(
                    {"sub_device_id": _("Sub-device not found.")}
                )
            attrs["sub_device"] = sub_device

        return attrs


class UserListSerializer(serializers.ModelSerializer):
    """Superuser user list with profile fields and structured station access."""

    username = UsernameField(read_only=True)
    access = serializers.SerializerMethodField()
    date_joined = PersianDateTimeField(interval=timedelta(minutes=1), read_only=True)
    last_login = PersianDateTimeField(interval=timedelta(minutes=1), read_only=True)

    class Meta:
        model = User
        fields = (
            "uuid",
            "username",
            "first_name",
            "last_name",
            "email",
            "mobile_number",
            "is_superuser",
            "is_active",
            "date_joined",
            "last_login",
            "access",
        )
        read_only_fields = fields

    def get_access(self, user):
        return StationAccessService.get_user_access_summary(user)


class UserProfileUpdateSerializer(serializers.ModelSerializer):
    """A superuser edits another user's profile, flags, and optional station access."""

    username = UserUniqueUsernameField()
    mobile_number = UserUniqueMobileNumberField(
        required=False, allow_null=True, allow_blank=True
    )
    first_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True
    )
    last_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    is_superuser = serializers.BooleanField()
    is_staff = serializers.BooleanField(required=False)
    is_mobile_verified = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)
    access = UserAccessInputSerializer(required=False, write_only=True)

    class Meta:
        model = User
        fields = (
            "uuid",
            "username",
            "first_name",
            "last_name",
            "email",
            "mobile_number",
            "is_superuser",
            "is_staff",
            "is_mobile_verified",
            "is_active",
            "access",
        )
        read_only_fields = ("uuid",)

    @transaction.atomic
    def update(self, instance, validated_data):
        access_data = validated_data.pop("access", None)
        is_superuser = validated_data["is_superuser"]
        update_fields = ["username", "is_superuser", "is_staff"]

        instance.username = validated_data["username"]
        instance.is_superuser = is_superuser
        if "is_staff" in validated_data:
            instance.is_staff = bool(validated_data["is_staff"]) or is_superuser
        elif is_superuser:
            instance.is_staff = True

        for optional_field in (
            "first_name",
            "last_name",
            "email",
            "mobile_number",
            "is_mobile_verified",
            "is_active",
        ):
            if optional_field in validated_data:
                val = validated_data[optional_field]
                if optional_field == "mobile_number" and val == "":
                    val = None
                setattr(instance, optional_field, val)
                update_fields.append(optional_field)

        try:
            instance.save(update_fields=update_fields)
        except IntegrityError as exc:
            _raise_integrity_as_drf_validation_error(exc)

        request = self.context.get("request")
        actor = getattr(request, "user", None)
        if access_data is not None:
            StationAccessService.set_user_access(
                instance,
                all_stations=access_data.get("all_stations", False),
                categories=access_data.get("categories", ()),
                device_ids=access_data.get("device_ids", ()),
                sub_device_ids=access_data.get("sub_device_ids", ()),
                group_ids=access_data.get("group_ids", None),
                level=access_data.get(
                    "access_level", HistoricalAccessLevel.HISTORY_READ
                ),
                granted_by=actor,
                expires_at=access_data.get("expires_at"),
            )

        UserService.record_audit(
            actor,
            "UPDATE",
            instance,
            changes={
                "updated_fields": update_fields,
                "access_updated": access_data is not None,
            },
        )
        return instance

    def to_representation(self, instance):
        return UserListSerializer(instance).data


class AdminUserSerializer(serializers.ModelSerializer):
    """
    Superuser creates either another superuser or a regular user, optionally
    granting initial historical-data station access atomically in one request.
    """

    username = UserUniqueUsernameField()
    mobile_number = UserUniqueMobileNumberField(
        required=False, allow_null=True, allow_blank=True
    )
    first_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True, default=""
    )
    last_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True, default=""
    )
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    re_password = serializers.CharField(
        write_only=True, style={"input_type": "password"}
    )
    is_superuser = serializers.BooleanField()
    is_staff = serializers.BooleanField(required=False)
    is_mobile_verified = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(default=True)
    access = UserAccessInputSerializer(required=False, write_only=True)

    class Meta:
        model = User
        fields = (
            "uuid",
            "username",
            "first_name",
            "last_name",
            "email",
            "mobile_number",
            "password",
            "re_password",
            "is_superuser",
            "is_staff",
            "is_mobile_verified",
            "is_active",
            "access",
        )
        read_only_fields = ("uuid",)

    def validate(self, attrs):
        request = self.context.get("request")
        actor = getattr(request, "user", None)
        if actor is None or not actor.is_authenticated or not actor.is_superuser:
            raise serializers.ValidationError(_("Only a superuser can create users."))
        if attrs["password"] != attrs["re_password"]:
            raise serializers.ValidationError(
                {"re_password": _("The two password fields didn’t match.")}
            )
        mobile_val = attrs.get("mobile_number") or None
        candidate = User(
            username=attrs["username"],
            email=attrs.get("email", ""),
            mobile_number=mobile_val,
        )
        try:
            password_validation.validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password")
        validated_data.pop("re_password")
        access_data = validated_data.pop("access", None)
        is_superuser = validated_data["is_superuser"]
        is_staff = bool(validated_data.get("is_staff", is_superuser)) or is_superuser
        is_mobile_verified = bool(validated_data.get("is_mobile_verified", False))
        is_active = validated_data.get("is_active", True)
        mobile_val = validated_data.get("mobile_number") or None

        user = User(
            username=validated_data["username"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
            email=validated_data.get("email", ""),
            mobile_number=mobile_val,
            is_superuser=is_superuser,
            is_staff=is_staff,
            is_mobile_verified=is_mobile_verified,
            is_active=is_active,
        )
        user.set_password(password)
        try:
            user.save()
        except IntegrityError as exc:
            _raise_integrity_as_drf_validation_error(exc)

        request = self.context.get("request")
        actor = getattr(request, "user", None)
        if access_data is not None:
            StationAccessService.set_user_access(
                user,
                all_stations=access_data.get("all_stations", False),
                categories=access_data.get("categories", ()),
                device_ids=access_data.get("device_ids", ()),
                sub_device_ids=access_data.get("sub_device_ids", ()),
                group_ids=access_data.get("group_ids", None),
                level=access_data.get(
                    "access_level", HistoricalAccessLevel.HISTORY_READ
                ),
                granted_by=actor,
                expires_at=access_data.get("expires_at"),
            )

        UserService.record_audit(
            actor,
            "CREATE",
            user,
            changes={
                "username": user.username,
                "is_superuser": user.is_superuser,
                "access_assigned": access_data is not None,
            },
        )
        return user

    def to_representation(self, instance):
        return UserListSerializer(instance).data


class SetPasswordSerializer(serializers.Serializer):
    """A superuser sets a new password for someone else."""

    new_password = serializers.CharField(
        write_only=True, style={"input_type": "password"}
    )
    re_new_password = serializers.CharField(
        write_only=True, style={"input_type": "password"}
    )

    def validate_new_password(self, value):
        try:
            password_validation.validate_password(
                value, user=self.context.get("target_user")
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["re_new_password"]:
            raise serializers.ValidationError(
                {"re_new_password": _("The two password fields didn’t match.")}
            )
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True,
        style={"input_type": "password"},
        error_messages={"blank": _("This field may not be blank.")},
    )
    new_password = serializers.CharField(
        write_only=True,
        style={"input_type": "password"},
        error_messages={"blank": _("This field may not be blank.")},
    )
    re_new_password = serializers.CharField(
        write_only=True,
        style={"input_type": "password"},
        error_messages={"blank": _("This field may not be blank.")},
    )

    def to_representation(self, instance):
        return {}

    def create(self, validated_data):
        raise NotImplementedError("`create()` must be implemented.")

    def update(self, instance, validated_data):
        return UserService.change_password(
            user=instance, new_password=validated_data["new_password"]
        )

    def validate_current_password(self, value):
        if self.instance and UserService.check_password(
            user=self.instance, password=value
        ):
            return value
        raise ValidationError(_("Current password has been entered wrong !"))

    def validate_new_password(self, value):
        try:
            password_validation.validate_password(value, user=self.instance)
        except DjangoValidationError as exc:
            raise ValidationError(list(exc.messages))
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["re_new_password"]:
            raise ValidationError(
                {"re_new_password": _("The two password fields didn’t match.")}
            )
        if attrs["current_password"] == attrs["new_password"]:
            raise ValidationError(
                _("New password and current password should not be same !")
            )
        return attrs


class SuggestUsernameSerializer(serializers.Serializer):
    """
    Validates inputs for suggesting an editable username from a source station,
    manually provided province/city Latin initials, and mobile number.
    """

    device_id = serializers.IntegerField(min_value=1)
    province_initial = serializers.CharField(max_length=10)
    city_initial = serializers.CharField(max_length=10)
    mobile_number = serializers.CharField(max_length=20)
    exclude_user_uuid = serializers.UUIDField(required=False, allow_null=True)
    include_password = serializers.BooleanField(required=False, default=False)

    def validate_device_id(self, value):
        device = Device.objects.filter(pk=value).first()
        if device is None:
            raise serializers.ValidationError(_("Device not found."))
        self._device = device
        return value

    def generate(self) -> dict:
        try:
            suggestion = UsernameSuggestionService.suggest_username(
                device=self._device,
                province_initial=self.validated_data["province_initial"],
                city_initial=self.validated_data["city_initial"],
                mobile_number=self.validated_data["mobile_number"],
                exclude_user_uuid=self.validated_data.get("exclude_user_uuid"),
            )
        except DjangoValidationError as exc:
            if getattr(exc, "message_dict", None):
                raise ValidationError(exc.message_dict)
            raise ValidationError(list(exc.messages))

        payload = suggestion.as_dict()
        if self.validated_data.get("include_password"):
            payload["suggested_password"] = PasswordGeneratorService.generate_password(
                length=DEFAULT_GENERATED_PASSWORD_LENGTH,
                username=suggestion.suggested_username,
                mobile_number=self.validated_data["mobile_number"],
            )
        return payload


class CheckUsernameSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=64)
    exclude_user_uuid = serializers.UUIDField(required=False, allow_null=True)

    def check_availability(self) -> dict:
        try:
            return UsernameSuggestionService.check_username(
                self.validated_data["username"],
                exclude_user_uuid=self.validated_data.get("exclude_user_uuid"),
            )
        except DjangoValidationError as exc:
            if getattr(exc, "message_dict", None):
                raise ValidationError(exc.message_dict)
            raise ValidationError(list(exc.messages))


class GeneratePasswordSerializer(serializers.Serializer):
    length = serializers.IntegerField(
        min_value=DEFAULT_GENERATED_PASSWORD_LENGTH,
        max_value=MAX_GENERATED_PASSWORD_LENGTH,
        required=False,
        default=DEFAULT_GENERATED_PASSWORD_LENGTH,
    )
    username = serializers.CharField(required=False, allow_blank=True, default="")
    mobile_number = serializers.CharField(required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")

    def generate(self) -> dict:
        try:
            pwd = PasswordGeneratorService.generate_password(
                length=self.validated_data["length"],
                username=self.validated_data.get("username") or None,
                mobile_number=self.validated_data.get("mobile_number") or None,
                email=self.validated_data.get("email") or None,
            )
        except DjangoValidationError as exc:
            if getattr(exc, "message_dict", None):
                raise ValidationError(exc.message_dict)
            raise ValidationError(list(exc.messages))
        return {"password": pwd, "length": len(pwd)}
