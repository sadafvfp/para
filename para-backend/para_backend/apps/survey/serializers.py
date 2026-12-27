from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.urls import NoReverseMatch, reverse
from rest_framework import serializers

from para_backend.apps.custom.serializers.fields import PersianDateTimeField
from .forms import normalize_iran_phone
from .models import (
    DEVICES,
    QUESTION4_1,
    DeviceCount,
    Submission,
    phone_validator,
)
from .services import get_s4_q1_labels

_VALID_S4_Q1_CODES = {code for code, _ in QUESTION4_1}


class DeviceCountSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceCount
        fields = ["id", "device_name", "count"]
        read_only_fields = ["id"]


class PublicSurveySubmitSerializer(serializers.ModelSerializer):
    """
    Public JSON submission serializer for SPA frontends (mirrors ``SurveyForm``
    validation, Persian digit normalization, and atomic ``DeviceCount`` creation).
    """

    phone_number = serializers.CharField(max_length=25)
    s4_q1 = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        error_messages={"min_length": "لطفاً حداقل یک گزینه را انتخاب کنید."},
    )
    devices = DeviceCountSerializer(many=True, required=False)

    class Meta:
        model = Submission
        fields = [
            "id",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "state",
            "center_name",
            "job_position",
            "s2_q1",
            "s2_q2",
            "s2_q3",
            "s2_q4",
            "s2_q5",
            "s4_q1",
            "s4_q2",
            "suggestions",
            "devices",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_phone_number(self, value: str) -> str:
        normalized = normalize_iran_phone(value)
        phone_validator(normalized)
        return normalized

    def validate_s4_q1(self, value: list[int]) -> list[int]:
        deduped = list(dict.fromkeys(int(v) for v in value))
        invalid = [v for v in deduped if v not in _VALID_S4_Q1_CODES]
        if invalid:
            raise serializers.ValidationError(f"کد تجهیزات نامعتبر است: {invalid}")
        return deduped

    @transaction.atomic
    def create(self, validated_data):
        devices_input = validated_data.pop("devices", None)
        submission = Submission.objects.create(**validated_data)

        if devices_input is not None:
            counts_by_name = {
                str(item["device_name"]).strip(): int(item.get("count", 0))
                for item in devices_input
                if str(item.get("device_name", "")).strip()
            }
            ordered_rows = []
            seen = set()
            for default_name in DEVICES:
                ordered_rows.append(
                    DeviceCount(
                        submission=submission,
                        device_name=default_name,
                        count=counts_by_name.get(default_name, 0),
                    )
                )
                seen.add(default_name)
            for extra_name, cnt in counts_by_name.items():
                if extra_name not in seen:
                    ordered_rows.append(
                        DeviceCount(
                            submission=submission,
                            device_name=extra_name,
                            count=cnt,
                        )
                    )
        else:
            ordered_rows = [
                DeviceCount(submission=submission, device_name=name, count=0)
                for name in DEVICES
            ]

        DeviceCount.objects.bulk_create(ordered_rows)
        return submission


class PanelSubmissionListSerializer(serializers.ModelSerializer):
    persian_created_at = PersianDateTimeField(
        source="created_at", interval=timedelta(minutes=1), read_only=True
    )
    s2_q2_display = serializers.CharField(source="get_s2_q2_display", read_only=True)
    s4_q2_display = serializers.CharField(source="get_s4_q2_display", read_only=True)
    s4_q1_labels = serializers.SerializerMethodField()
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = [
            "id",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "state",
            "center_name",
            "job_position",
            "s2_q2",
            "s2_q2_display",
            "s4_q1",
            "s4_q1_labels",
            "s4_q2",
            "s4_q2_display",
            "created_at",
            "persian_created_at",
            "pdf_url",
        ]

    def get_s4_q1_labels(self, obj: Submission) -> list[str]:
        return get_s4_q1_labels(obj.s4_q1)

    def get_pdf_url(self, obj: Submission) -> str | None:
        try:
            url = reverse("panel-survey-submission-pdf", args=[obj.pk])
        except NoReverseMatch:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request is not None else url


class PanelSubmissionDetailSerializer(PanelSubmissionListSerializer):
    s2_q1_display = serializers.CharField(source="get_s2_q1_display", read_only=True)
    s2_q3_display = serializers.CharField(source="get_s2_q3_display", read_only=True)
    s2_q4_display = serializers.CharField(source="get_s2_q4_display", read_only=True)
    s2_q5_display = serializers.CharField(source="get_s2_q5_display", read_only=True)
    devices = DeviceCountSerializer(many=True, read_only=True)

    class Meta(PanelSubmissionListSerializer.Meta):
        fields = [
            "id",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "state",
            "center_name",
            "job_position",
            "s2_q1",
            "s2_q1_display",
            "s2_q2",
            "s2_q2_display",
            "s2_q3",
            "s2_q3_display",
            "s2_q4",
            "s2_q4_display",
            "s2_q5",
            "s2_q5_display",
            "s4_q1",
            "s4_q1_labels",
            "s4_q2",
            "s4_q2_display",
            "suggestions",
            "devices",
            "created_at",
            "persian_created_at",
            "pdf_url",
        ]


class PanelSubmissionExcelSerializer(serializers.ModelSerializer):
    """Flat representation for staff Excel exports via ``FastXLSXRenderer``."""

    persian_datetime = PersianDateTimeField(
        source="created_at",
        interval=timedelta(minutes=1),
        read_only=True,
        label="تاریخ ثبت",
    )
    s2_q1_label = serializers.CharField(
        source="get_s2_q1_display", read_only=True, label="آخرین کالیبراسیون WBGT"
    )
    s2_q2_label = serializers.CharField(
        source="get_s2_q2_display", read_only=True, label="کیفیت خدمات"
    )
    s2_q3_label = serializers.CharField(
        source="get_s2_q3_display", read_only=True, label="صحت عملکرد صرفاً با نمایش عدد"
    )
    s2_q4_label = serializers.CharField(
        source="get_s2_q4_display", read_only=True, label="مهم‌ترین عامل اعتبار نتایج"
    )
    s2_q5_label = serializers.CharField(
        source="get_s2_q5_display", read_only=True, label="سازوکار اطمینان از صحت تجهیزات"
    )
    s4_q1_text = serializers.SerializerMethodField(label="تجهیزات نیازمند خدمات")
    s4_q2_label = serializers.CharField(
        source="get_s4_q2_display", read_only=True, label="تمایل به ارسال سایر تجهیزات"
    )
    devices_summary = serializers.SerializerMethodField(label="تعداد تجهیزات موجود")

    class Meta:
        model = Submission
        fields = [
            "id",
            "persian_datetime",
            "first_name",
            "last_name",
            "phone_number",
            "email",
            "state",
            "center_name",
            "job_position",
            "s2_q1_label",
            "s2_q2_label",
            "s2_q3_label",
            "s2_q4_label",
            "s2_q5_label",
            "devices_summary",
            "s4_q1_text",
            "s4_q2_label",
            "suggestions",
        ]

    def get_s4_q1_text(self, obj: Submission) -> str:
        return "، ".join(get_s4_q1_labels(obj.s4_q1))

    def get_devices_summary(self, obj: Submission) -> str:
        items = [f"{d.device_name}: {d.count}" for d in obj.devices.all() if d.count > 0]
        return " | ".join(items) if items else "-"
