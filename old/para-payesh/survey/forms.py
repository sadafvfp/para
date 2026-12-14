from django import forms
from django.db import transaction
import re

from .models import (
    DEVICES,
    QUESTION4_1,
    DeviceCount,
    Submission,
)

S2 = ["s2_q1", "s2_q2", "s2_q3", "s2_q4", "s2_q5"]
S4 = ["s4_q1", "s4_q2"]
RADIO_FIELDS = S2 + ["s4_q2"]

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


class SurveyForm(forms.ModelForm):
    # multiple choice (checkboxes)
    s4_q1 = forms.MultipleChoiceField(
        label=Submission._meta.get_field("s4_q1").verbose_name,
        choices=QUESTION4_1,
        widget=forms.CheckboxSelectMultiple,
        required=True,
        error_messages={"required": "لطفاً حداقل یک گزینه را انتخاب کنید."},
    )

    class Meta:
        model = Submission
        fields = [
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "state",
            "center_name",
            "job_position",
            *S2,
            *S4,
            "suggestions",
        ]
        widgets = {
            "first_name": forms.TextInput(attrs={"placeholder": "نام"}),
            "last_name": forms.TextInput(attrs={"placeholder": "نام خانوادگی"}),
            # "email": forms.EmailInput(
            #     attrs={"placeholder": "example@mail.com", "dir": "ltr"}
            # ),
            # "phone_number": forms.TextInput(
            #     attrs={"placeholder": "09123456789", "dir": "ltr"}
            # ),
            "email": forms.EmailInput(
                attrs={
                    "placeholder": "example@mail.com",
                    "dir": "ltr",
                    "data-validate": "email",
                }
            ),
            "phone_number": forms.TextInput(
                attrs={
                    "placeholder": "09123456789",
                    "dir": "ltr",
                    "inputmode": "tel",
                    "data-validate": "phone",
                }
            ),
            "center_name": forms.TextInput(attrs={"placeholder": "نام مرکز"}),
            "job_position": forms.TextInput(attrs={"placeholder": "سمت شغلی"}),
            "suggestions": forms.Textarea(
                attrs={"rows": 5, "placeholder": "پیشنهادات خود را بنویسید..."}
            ),
            **{name: forms.RadioSelect for name in RADIO_FIELDS},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # remove the blank "---------" choice from radio groups
        for name in RADIO_FIELDS:
            self.fields[name].choices = [
                c for c in self.fields[name].choices if c[0] != ""
            ]
            self.fields[name].required = True

        self.fields["state"].choices = [("", "انتخاب استان...")] + [
            c for c in self.fields["state"].choices if c[0] != ""
        ]

        # 8 device-count fields
        for i, name in enumerate(DEVICES):
            self.fields[f"device_{i}"] = forms.IntegerField(
                label=name,
                min_value=0,
                initial=0,
                required=True,
                widget=forms.NumberInput(attrs={"min": 0, "dir": "ltr"}),
            )

    def clean_phone_number(self):
        v = self.cleaned_data["phone_number"].translate(DIGITS)
        return re.sub(r"[\s-]", "", v)

    def clean_s4_q1(self):
        # checkbox values come as strings -> store as list of ints
        return [int(v) for v in self.cleaned_data["s4_q1"]]

    # helpers used in the template
    @property
    def personal_fields(self):
        return [self[n] for n in ("first_name", "last_name", "email", "phone_number")]

    @property
    def center_fields(self):
        return [self[n] for n in ("state", "center_name", "job_position")]

    @property
    def section2_fields(self):
        return [self[n] for n in S2]

    @property
    def section4_fields(self):
        return [self[n] for n in S4]

    @property
    def device_fields(self):
        return [self[f"device_{i}"] for i in range(len(DEVICES))]

    @transaction.atomic
    def save(self, commit=True):
        submission = super().save(commit=commit)
        if commit:
            DeviceCount.objects.bulk_create(
                [
                    DeviceCount(
                        submission=submission,
                        device_name=name,
                        count=self.cleaned_data[f"device_{i}"],
                    )
                    for i, name in enumerate(DEVICES)
                ]
            )
        return submission
