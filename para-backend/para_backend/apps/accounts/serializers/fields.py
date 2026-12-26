from django.utils.translation import gettext_lazy as _

from para_backend.apps.custom.serializers.fields import (
    EmailField,
    MobileNumberField,
    UsernameField,
)
from ..credentials import normalize_digits
from ..validators import UserUniqueSerializerFieldValidator


class UserEmailField(EmailField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 254)
        super(UserEmailField, self).__init__(**kwargs)
        validator = UserUniqueSerializerFieldValidator(
            message=_("The email is already taken."),
            lookup="iexact",
        )
        self.validators.append(validator)


class UserUniqueUsernameField(UsernameField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 30)
        super(UserUniqueUsernameField, self).__init__(**kwargs)
        validator = UserUniqueSerializerFieldValidator(
            message=_("این نام کاربری قبلا استفاده شده"),
            lookup="iexact",
        )
        self.validators.append(validator)


class UserUniqueMobileNumberField(MobileNumberField):
    def __init__(self, **kwargs):
        super(UserUniqueMobileNumberField, self).__init__(**kwargs)
        validator = UserUniqueSerializerFieldValidator(
            message=_("The mobile number is already taken."),
            lookup="exact",
        )
        self.validators.append(validator)

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = normalize_digits(data)
            if data == "" and self.allow_null:
                return None
        return super().to_internal_value(data)

    def run_validators(self, value):
        if value in (None, ""):
            return
        super().run_validators(value)
