from __future__ import annotations

from dataclasses import dataclass
import re
import secrets
from typing import Any

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _

from para_backend.apps.device.models import (
    STATION_TYPE_USERNAME_PREFIX,
    Device,
    DeviceType,
)

_DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_ASCII_LETTER_RE = re.compile(r"^[A-Za-z]$")
_MOBILE_RE = re.compile(r"^09\d{9}$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9.-]+$")

# Visually unambiguous character pools (omits 0/O and 1/l/I so operators
# reading generated credentials over phone/SMS do not misread characters).
_UPPER_POOL = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_LOWER_POOL = "abcdefghijkmnopqrstuvwxyz"
_DIGIT_POOL = "23456789"
_ALL_POOL = _UPPER_POOL + _LOWER_POOL + _DIGIT_POOL

DEFAULT_GENERATED_PASSWORD_LENGTH = 8
MAX_GENERATED_PASSWORD_LENGTH = 64
MAX_USERNAME_LENGTH = 30


def normalize_digits(value: str | None) -> str:
    if value is None:
        return ""
    return str(value).strip().translate(_DIGIT_TRANSLATION)


@dataclass(frozen=True)
class UsernameSuggestion:
    suggested_username: str
    is_available: bool
    warning: str | None
    components: dict[str, str]
    source_device: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "suggested_username": self.suggested_username,
            "is_available": self.is_available,
            "warning": self.warning,
            "components": self.components,
            "source_device": self.source_device,
        }


class UsernameSuggestionService:
    """
    Generates editable username suggestions following the project convention:

        {station_type_prefix}{province_initial}{city_initial}{device_id_last_2_digits}{mobile_last_2_digits}

    Notes:
    - ``station_type_prefix`` comes from the explicit ``STATION_TYPE_USERNAME_PREFIX``
      mapping (never blind slicing).
    - ``province_initial`` and ``city_initial`` are supplied manually as single
      Latin letters (A-Z) so Persian station locations never require brittle
      transliteration tables.
    - Normalized to lowercase to match ``UsernameField`` and the case-insensitive
      database uniqueness constraint.
    - If a suggestion collides with an existing username, returns
      ``is_available=False`` with a warning instead of silently mutating it.
    - Purely an identifier helper — completely decoupled from station access grants.
    """

    @staticmethod
    def _clean_initial(raw: str | None, field_name: str) -> str:
        cleaned = (raw or "").strip()
        if not _ASCII_LETTER_RE.match(cleaned):
            raise DjangoValidationError(
                {
                    field_name: _(
                        "Must be a single English letter (A-Z)."
                    )
                }
            )
        return cleaned.lower()

    @staticmethod
    def _clean_mobile(raw: str | None) -> str:
        normalized = normalize_digits(raw)
        if not _MOBILE_RE.match(normalized):
            raise DjangoValidationError(
                {
                    "mobile_number": _(
                        "Enter a valid mobile number starting with 09 (11 digits)."
                    )
                }
            )
        return normalized

    @staticmethod
    def get_station_type_prefix(device_type: str) -> str:
        try:
            enum_val = DeviceType(device_type)
        except ValueError as exc:
            raise DjangoValidationError(
                {"device_id": _(f"Unsupported device type: '{device_type}'.")}
            ) from exc
        return STATION_TYPE_USERNAME_PREFIX[enum_val].lower()

    @classmethod
    def is_username_available(
        cls, username: str, *, exclude_user_uuid: Any = None
    ) -> bool:
        User = get_user_model()
        normalized = (username or "").strip().lower()
        qs = User.objects.filter(username__iexact=normalized)
        if exclude_user_uuid is not None:
            qs = qs.exclude(uuid=exclude_user_uuid)
        return not qs.exists()

    @classmethod
    def check_username(
        cls, username: str, *, exclude_user_uuid: Any = None
    ) -> dict[str, Any]:
        normalized = (username or "").strip().lower()
        if not normalized:
            raise DjangoValidationError({"username": _("This field may not be blank.")})
        if len(normalized) > MAX_USERNAME_LENGTH:
            raise DjangoValidationError(
                {
                    "username": _(
                        f"Ensure this field has no more than {MAX_USERNAME_LENGTH} characters."
                    )
                }
            )
        if not _USERNAME_RE.match(normalized):
            raise DjangoValidationError(
                {
                    "username": _(
                        "Enter a valid username. This value may contain only Letters, digits and ./- ."
                    )
                }
            )
        available = cls.is_username_available(
            normalized, exclude_user_uuid=exclude_user_uuid
        )
        return {
            "username": normalized,
            "is_available": available,
            "warning": None
            if available
            else str(
                _(
                    "این نام کاربری قبلا استفاده شده است. لطفا به صورت دستی ویرایش کنید."
                )
            ),
        }

    @classmethod
    def suggest_username(
        cls,
        *,
        device: Device,
        province_initial: str,
        city_initial: str,
        mobile_number: str,
        exclude_user_uuid: Any = None,
    ) -> UsernameSuggestion:
        errors: dict[str, list[str]] = {}
        type_prefix = None
        prov = None
        city = None
        mobile = None

        try:
            type_prefix = cls.get_station_type_prefix(device.device_type)
        except DjangoValidationError as exc:
            errors.update(exc.message_dict)

        try:
            prov = cls._clean_initial(province_initial, "province_initial")
        except DjangoValidationError as exc:
            errors.update(exc.message_dict)

        try:
            city = cls._clean_initial(city_initial, "city_initial")
        except DjangoValidationError as exc:
            errors.update(exc.message_dict)

        try:
            mobile = cls._clean_mobile(mobile_number)
        except DjangoValidationError as exc:
            errors.update(exc.message_dict)

        if errors:
            raise DjangoValidationError(errors)

        device_suffix = f"{int(device.device_id) % 100:02d}"
        mobile_suffix = mobile[-2:]
        candidate = f"{type_prefix}{prov}{city}{device_suffix}{mobile_suffix}"
        available = cls.is_username_available(
            candidate, exclude_user_uuid=exclude_user_uuid
        )
        warning = (
            None
            if available
            else str(
                _(
                    "این نام کاربری قبلا استفاده شده است. لطفا به صورت دستی ویرایش کنید."
                )
            )
        )

        return UsernameSuggestion(
            suggested_username=candidate,
            is_available=available,
            warning=warning,
            components={
                "station_type_prefix": type_prefix,
                "province_initial": prov,
                "city_initial": city,
                "device_id_suffix": device_suffix,
                "mobile_suffix": mobile_suffix,
            },
            source_device={
                "id": device.pk,
                "device_type": device.device_type,
                "device_id": device.device_id,
                "category": device.category,
                "station_name": device.station_name,
                "province": device.province,
                "city": device.city,
                "slug": device.slug,
            },
        )


class PasswordGeneratorService:
    """
    Generates cryptographically random passwords (default 8 characters) that are
    easy to transcribe (unambiguous characters) and guaranteed to pass all
    configured Django ``AUTH_PASSWORD_VALIDATORS``.
    """

    @classmethod
    def generate_password(
        cls,
        *,
        length: int = DEFAULT_GENERATED_PASSWORD_LENGTH,
        username: str | None = None,
        mobile_number: str | None = None,
        email: str | None = None,
        user: Any = None,
    ) -> str:
        if length < DEFAULT_GENERATED_PASSWORD_LENGTH or length > MAX_GENERATED_PASSWORD_LENGTH:
            raise DjangoValidationError(
                {
                    "length": _(
                        f"Password length must be between {DEFAULT_GENERATED_PASSWORD_LENGTH} "
                        f"and {MAX_GENERATED_PASSWORD_LENGTH}."
                    )
                }
            )

        candidate_user = user
        if candidate_user is None and any((username, mobile_number, email)):
            User = get_user_model()
            candidate_user = User(
                username=(username or "").strip().lower(),
                mobile_number=normalize_digits(mobile_number) or None,
                email=(email or "").strip().lower(),
            )

        rng = secrets.SystemRandom()
        for _ in range(25):
            chars = [
                secrets.choice(_UPPER_POOL),
                secrets.choice(_UPPER_POOL),
                secrets.choice(_LOWER_POOL),
                secrets.choice(_LOWER_POOL),
                secrets.choice(_DIGIT_POOL),
                secrets.choice(_DIGIT_POOL),
            ]
            chars.extend(secrets.choice(_ALL_POOL) for _ in range(length - len(chars)))
            rng.shuffle(chars)
            password = "".join(chars)
            try:
                password_validation.validate_password(password, user=candidate_user)
            except DjangoValidationError:
                continue
            return password

        raise RuntimeError("Unable to generate a password satisfying password validators.")
