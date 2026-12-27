from __future__ import annotations

import base64
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import quote

from django.db.models import Count, Sum
from django.template.loader import render_to_string

from .models import (
    DEVICES,
    PROVINCES,
    QUESTION2_1,
    QUESTION2_2,
    QUESTION2_3,
    QUESTION2_4,
    QUESTION2_5,
    QUESTION4_1,
    QUESTION4_2,
    DeviceCount,
    Submission,
)

SURVEY_STATIC_DIR = Path(__file__).resolve().parent / "static" / "survey"


class SurveyPDFEngineUnavailable(RuntimeError):
    """Raised when the optional ``fullbleed`` PDF engine is not installed."""


_PDF_CSS = """
@page { size: A4; margin: 8mm 10mm 8mm 10mm; }
html { direction: rtl; }
body {
    direction: rtl;
    font-family: "Vazirmatn";
    font-size: 8.2pt;
    line-height: 1.45;
    margin: 0;
    padding: 0;
    color: #252525;
    background: #fff;
}
* { box-sizing: border-box; }
.page-header {
    display: flex; align-items: center; justify-content: space-between;
    min-height: 55px; border-bottom: 1.5px solid #333;
    padding: 0 3px 6px; margin-bottom: 9px;
}
.page-header h1 { margin: 0; font-size: 18pt; font-weight: 700; text-align: center; }
.logo { width: 52px; height: 52px; object-fit: contain; }
.section { margin-bottom: 7px; break-inside: avoid; }
.section-heading {
    font-size: 9.8pt; font-weight: 700; background: #f0f0f0;
    border-right: 4px solid #555; padding: 4px 8px; margin: 0;
}
.info-grid {
    display: grid; grid-template-columns: 1fr 1fr;
    column-gap: 30px; row-gap: 0; padding: 5px 9px;
}
.info-item {
    min-height: 22px; padding: 2px 0; font-size: 8pt;
    border-bottom: 1px solid #ededed;
}
.info-item:nth-last-child(-n+2) { border-bottom: none; }
.info-label { font-weight: 700; margin-left: 5px; }
.info-value { color: #333; }
.section-body { padding: 5px 8px; }
.question { padding: 4px 0 5px; break-inside: avoid; border-bottom: 1px solid #e1e1e1; }
.question:last-child { border-bottom: none; padding-bottom: 2px; }
.q-row { display: flex; align-items: flex-start; gap: 7px; }
.q-number { min-width: 17px; font-weight: 700; font-size: 8.2pt; }
.q-content { flex: 1; min-width: 0; }
.q-text { font-weight: 700; font-size: 8pt; line-height: 1.45; margin-bottom: 2px; }
.answer { color: #333; padding-right: 7px; font-size: 8pt; line-height: 1.4; }
.answer::before { content: "پاسخ: "; font-weight: 700; }
.multiple-answer::before { content: ""; }
.answer-grid {
    display: grid; grid-template-columns: 1fr 1fr;
    column-gap: 20px; row-gap: 2px; margin-top: 2px;
}
.answer-option { padding: 1px 0; position: relative; padding-right: 10px; }
.answer-option::before { content: "•"; position: absolute; right: 0; }
.intro-question { font-weight: 700; font-size: 8pt; line-height: 1.45; margin-bottom: 5px; }
.devices { width: 100%; border-collapse: collapse; font-size: 7.8pt; table-layout: fixed; }
.devices th, .devices td { border-bottom: 1px solid #ddd; padding: 2px 7px; text-align: right; }
.devices th { background: #f0f0f0; font-weight: 700; border-top: 1px solid #ddd; }
.devices th:last-child, .devices td:last-child { width: 70px; text-align: center; vertical-align: middle; }
.devices th:first-child, .devices td:first-child { width: auto; }
.devices tbody tr:last-child td { border-bottom: none; }
.suggestions {
    border: 1px solid #ddd; border-radius: 4px; padding: 5px 8px;
    font-size: 8pt; line-height: 1.5; min-height: 32px; white-space: pre-wrap;
}
.ltr { direction: ltr; unicode-bidi: embed; }
strong { font-weight: 700; }
"""


def file_to_data_uri(path: Path) -> str:
    if not path.exists():
        return ""
    mime_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
    }
    mime = mime_types.get(path.suffix.lower(), "application/octet-stream")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def get_s4_q1_labels(codes: list[Any] | None) -> list[str]:
    choice_map = dict(QUESTION4_1)
    labels: list[str] = []
    for code in codes or []:
        try:
            labels.append(choice_map.get(int(code), f"کد نامشخص: {code}"))
        except (TypeError, ValueError):
            labels.append(f"کد نامشخص: {code}")
    return labels


def build_pdf_content_disposition(submission: Submission) -> str:
    ascii_name = f"submission-{submission.pk}.pdf"
    utf8_name = f"submission-{submission.pk}-{submission.first_name}-{submission.last_name}.pdf"
    return f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(utf8_name, safe="")}'


def render_submission_pdf(submission: Submission) -> bytes:
    try:
        import fullbleed  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SurveyPDFEngineUnavailable(
            "PDF rendering requires the optional 'fullbleed' package to be installed."
        ) from exc

    selected_equipment = get_s4_q1_labels(submission.s4_q1)
    questions = [
        {
            "number": idx,
            "question": Submission._meta.get_field(field_name).verbose_name,
            "answer": getattr(submission, f"get_{field_name}_display")(),
        }
        for idx, field_name in enumerate(
            ("s2_q1", "s2_q2", "s2_q3", "s2_q4", "s2_q5"), start=1
        )
    ]
    section4_questions = [
        {
            "number": 1,
            "question": Submission._meta.get_field("s4_q1").verbose_name,
            "answer": selected_equipment,
            "is_multiple": True,
        },
        {
            "number": 2,
            "question": Submission._meta.get_field("s4_q2").verbose_name,
            "answer": submission.get_s4_q2_display(),
            "is_multiple": False,
        },
    ]

    fanpaya_logo = file_to_data_uri(SURVEY_STATIC_DIR / "img" / "fanpaya.png")
    pakimen_logo = file_to_data_uri(SURVEY_STATIC_DIR / "img" / "pakimen.ico")

    html = render_to_string(
        "survey/submission_pdf.html",
        {
            "submission": submission,
            "questions": questions,
            "section4_questions": section4_questions,
            "selected_equipment": selected_equipment,
            "devices": submission.devices.all(),
            "fanpaya_logo": fanpaya_logo,
            "pakimen_logo": pakimen_logo,
        },
    )

    fonts_dir = SURVEY_STATIC_DIR / "fonts"
    font_files = [
        str(p)
        for p in (fonts_dir / "Vazirmatn-Regular.ttf", fonts_dir / "Vazirmatn-Bold.ttf")
        if p.exists()
    ]

    engine = fullbleed.PdfEngine(
        page_width="210mm",
        page_height="297mm",
        margin="0mm",
        font_files=font_files,
        document_lang="fa",
        document_title=f"پرسشنامه - {submission.first_name} {submission.last_name}",
    )
    return engine.render_pdf(html, _PDF_CSS)


def get_survey_schema() -> dict[str, Any]:
    def _choices(items):
        return [{"value": val, "label": label} for val, label in items]

    return {
        "provinces": list(PROVINCES),
        "devices": list(DEVICES),
        "section2": [
            {
                "field": "s2_q1",
                "label": str(Submission._meta.get_field("s2_q1").verbose_name),
                "choices": _choices(QUESTION2_1),
            },
            {
                "field": "s2_q2",
                "label": str(Submission._meta.get_field("s2_q2").verbose_name),
                "choices": _choices(QUESTION2_2),
            },
            {
                "field": "s2_q3",
                "label": str(Submission._meta.get_field("s2_q3").verbose_name),
                "choices": _choices(QUESTION2_3),
            },
            {
                "field": "s2_q4",
                "label": str(Submission._meta.get_field("s2_q4").verbose_name),
                "choices": _choices(QUESTION2_4),
            },
            {
                "field": "s2_q5",
                "label": str(Submission._meta.get_field("s2_q5").verbose_name),
                "choices": _choices(QUESTION2_5),
            },
        ],
        "section4": [
            {
                "field": "s4_q1",
                "label": str(Submission._meta.get_field("s4_q1").verbose_name),
                "multiple": True,
                "choices": _choices(QUESTION4_1),
            },
            {
                "field": "s4_q2",
                "label": str(Submission._meta.get_field("s4_q2").verbose_name),
                "multiple": False,
                "choices": _choices(QUESTION4_2),
            },
        ],
    }


def get_survey_summary() -> dict[str, Any]:
    total = Submission.objects.count()
    by_state = list(
        Submission.objects.values("state")
        .annotate(count=Count("id"))
        .order_by("-count", "state")
    )

    def _dist(field: str, choices: list[tuple[int, str]]):
        raw = {
            row[field]: row["count"]
            for row in Submission.objects.values(field).annotate(count=Count("id"))
        }
        return [
            {"value": code, "label": label, "count": raw.get(code, 0)}
            for code, label in choices
        ]

    s4_q1_counter: Counter[int] = Counter()
    for codes in Submission.objects.values_list("s4_q1", flat=True):
        for code in codes or []:
            try:
                s4_q1_counter[int(code)] += 1
            except (TypeError, ValueError):
                pass

    device_totals = list(
        DeviceCount.objects.values("device_name")
        .annotate(total_count=Sum("count"), centers_reporting=Count("id"))
        .order_by("-total_count", "device_name")
    )

    return {
        "total_submissions": total,
        "by_state": by_state,
        "distributions": {
            "s2_q1": _dist("s2_q1", QUESTION2_1),
            "s2_q2": _dist("s2_q2", QUESTION2_2),
            "s2_q3": _dist("s2_q3", QUESTION2_3),
            "s2_q4": _dist("s2_q4", QUESTION2_4),
            "s2_q5": _dist("s2_q5", QUESTION2_5),
            "s4_q1": [
                {"value": code, "label": label, "count": s4_q1_counter.get(code, 0)}
                for code, label in QUESTION4_1
            ],
            "s4_q2": _dist("s4_q2", QUESTION4_2),
        },
        "device_inventory_totals": device_totals,
    }
