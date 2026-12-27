"""Tests for Survey public HTML/REST views, Panel management API, export, PDF, and Admin."""

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import Client
import pytest
from rest_framework.test import APIClient

from para_backend.apps.survey.models import DEVICES, DeviceCount, Submission
from para_backend.apps.survey.services import build_pdf_content_disposition

User = get_user_model()


def _valid_html_form_payload():
    payload = {
        "first_name": "علی",
        "last_name": "رضایی",
        "email": "ali@example.com",
        "phone_number": "۰۹۱۲۳۴۵۶۷۸۹",
        "state": "فارس",
        "center_name": "مرکز بهداشت شیراز",
        "job_position": "کارشناس بهداشت حرفه‌ای",
        "s2_q1": "1",
        "s2_q2": "1",
        "s2_q3": "3",
        "s2_q4": "5",
        "s2_q5": "1",
        "s4_q1": ["1", "2", "4"],
        "s4_q2": "1",
        "suggestions": "خدمات عالی بود.",
    }
    for i in range(len(DEVICES)):
        payload[f"device_{i}"] = str(i)
    return payload


@pytest.mark.django_db
@pytest.mark.urls("para_backend.urls.api")
def test_public_survey_html_form_and_json_api():
    client = Client()

    # 1. Public HTML form GET + POST
    get_resp = client.get("/survey/")
    assert get_resp.status_code == 200
    assert "پرسشنامه" in get_resp.content.decode("utf-8")
    assert "pakimen.ico" in get_resp.content.decode("utf-8")

    post_resp = client.post("/survey/", data=_valid_html_form_payload())
    assert post_resp.status_code == 302
    assert post_resp["Location"].endswith("/survey/thanks/")

    thanks_resp = client.get("/survey/thanks/")
    assert thanks_resp.status_code == 200

    sub = Submission.objects.get()
    assert sub.phone_number == "09123456789"
    assert sub.s4_q1 == [1, 2, 4]
    assert sub.devices.count() == len(DEVICES)

    # 2. Public REST schema + SPA submission
    api = APIClient()
    schema_resp = api.get("/survey/api/schema/")
    assert schema_resp.status_code == 200
    assert len(schema_resp.json()["provinces"]) == 31
    assert len(schema_resp.json()["devices"]) == len(DEVICES)

    submit_resp = api.post(
        "/survey/api/submissions/",
        {
            "first_name": "سارا",
            "last_name": "کریمی",
            "phone_number": "۰۹۱۳۱۱۱۲۲۳۳",
            "state": "تهران",
            "center_name": "آزمایشگاه تهران",
            "job_position": "مدیر فنی",
            "s2_q1": 2,
            "s2_q2": 2,
            "s2_q3": 1,
            "s2_q4": 2,
            "s2_q5": 3,
            "s4_q1": [2, 3],
            "s4_q2": 2,
            "devices": [{"device_name": DEVICES[1], "count": 5}],
        },
        format="json",
    )
    assert submit_resp.status_code == 201
    assert Submission.objects.count() == 2
    sub2 = Submission.objects.get(pk=submit_resp.json()["id"])
    assert sub2.phone_number == "09131112233"
    assert DeviceCount.objects.get(submission=sub2, device_name=DEVICES[1]).count == 5


@pytest.mark.django_db
@pytest.mark.urls("para_backend.urls.panel")
def test_panel_survey_management_export_summary_pdf_and_admin(mocker):
    superuser = User.objects.create_superuser(
        username="survey_admin", email="s@test.local", password="StrongPassword123!"
    )
    regular = User.objects.create_user(
        username="survey_user", email="u@test.local", password="StrongPassword123!"
    )

    sub = Submission.objects.create(
        first_name="مریم",
        last_name="احمدی",
        phone_number="09121234567",
        state="اصفهان",
        center_name="مرکز اصفهان",
        job_position="کارشناس",
        s2_q1=1,
        s2_q2=1,
        s2_q3=2,
        s2_q4=5,
        s2_q5=1,
        s4_q1=[1, 4],
        s4_q2=1,
        suggestions="خوب",
    )
    DeviceCount.objects.create(submission=sub, device_name=DEVICES[0], count=3)

    api = APIClient()
    api.force_authenticate(user=regular)
    assert api.get("/survey/submissions/").status_code == 403
    assert api.get("/survey/summary/").status_code == 403

    api.force_authenticate(user=superuser)

    # List & filter
    list_resp = api.get("/survey/submissions/?state=اصفهان")
    assert list_resp.status_code == 200
    assert list_resp.json()["count"] == 1
    assert list_resp.json()["results"][0]["s4_q1_labels"] == [
        "دیتالاگر دما و رطوبت",
        "صداسنج",
    ]

    # Detail
    detail_resp = api.get(f"/survey/submissions/{sub.pk}/")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["devices"][0]["count"] == 3

    # Summary analytics
    summary_resp = api.get("/survey/summary/")
    assert summary_resp.status_code == 200
    assert summary_resp.json()["total_submissions"] == 1
    assert summary_resp.json()["by_state"][0]["state"] == "اصفهان"

    # Excel export
    excel_resp = api.get("/survey/submissions/export/")
    assert excel_resp.status_code == 200
    assert "spreadsheetml" in excel_resp["Content-Type"]
    assert excel_resp.content[:2] == b"PK"

    # PDF Content-Disposition is strictly latin-1 header safe (RFC 5987)
    cd = build_pdf_content_disposition(sub)
    cd.encode("latin-1")
    assert "filename*=UTF-8''" in cd

    # PDF endpoint returns rendered bytes when mocked (or 503 cleanly if fullbleed missing)
    mocker.patch(
        "para_backend.apps.survey.views_panel.render_submission_pdf",
        return_value=b"%PDF-1.4 mock",
    )
    pdf_resp = api.get(f"/survey/submissions/{sub.pk}/pdf/")
    assert pdf_resp.status_code == 200
    assert pdf_resp["Content-Type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    # Delete
    assert api.delete(f"/survey/submissions/{sub.pk}/").status_code == 204
    assert Submission.objects.count() == 0

    # Admin registration check when admin app is installed
    if apps.is_installed("django.contrib.admin"):
        from django.contrib import admin as django_admin

        assert Submission in django_admin.site._registry
