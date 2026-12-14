from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .models import DeviceCount, Submission

class DeviceCountInline(admin.TabularInline):
    model = DeviceCount
    extra = 0
    can_delete = False

@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "first_name",
        "last_name",
        "center_name",
        "state",
        "job_position",
        "created_at",
        "pdf_button",
    )

    list_display_links = (
        "id",
        "first_name",
        "last_name",
    )

    list_filter = (
        "state",
        "created_at",
    )

    search_fields = (
        "first_name",
        "last_name",
        "center_name",
        "email",
        "phone_number",
    )

    ordering = ("-created_at",)

    readonly_fields = (
        "created_at",
        "pdf_button_detail",
    )

    inlines = [
        DeviceCountInline,
    ]

    fieldsets = (
        (
            "اطلاعات فردی",
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "email",
                    "phone_number",
                )
            },
        ),
        (
            "اطلاعات مرکز",
            {
                "fields": (
                    "state",
                    "center_name",
                    "job_position",
                )
            },
        ),
        (
            "ارزیابی تجربه دریافت خدمات",
            {
                "fields": (
                    "s2_q1",
                    "s2_q2",
                    "s2_q3",
                    "s2_q4",
                    "s2_q5",
                )
            },
        ),
        (
            "تجهیزات و نیازهای مجموعه",
            {
                "fields": (
                    "s4_q1",
                    "s4_q2",
                    "suggestions",
                )
            },
        ),
        (
            "اطلاعات سیستم",
            {
                "fields": (
                    "created_at",
                    "pdf_button_detail",
                )
            },
        ),
    )

    @admin.display(description="PDF")
    def pdf_button(self, obj):

        if not obj.pk:
            return "-"

        url = reverse(
            "survey:submission_pdf",
            args=[obj.pk],
        )

        return format_html(
            '<a class="button" href="{}" target="_blank">' "دانلود PDF" "</a>",
            url,
        )

    @admin.display(description="دانلود فرم")
    def pdf_button_detail(self, obj):

        if not obj.pk:
            return "-"

        url = reverse(
            "survey:submission_pdf",
            args=[obj.pk],
        )

        return format_html(
            '<a class="button" href="{}" target="_blank">' "دانلود PDF این فرم" "</a>",
            url,
        )

    class Media:
        css = {"all": ("admin/css/custom.css",)}