import base64
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render, get_object_or_404
from django.template.loader import render_to_string


import fullbleed

from .forms import SurveyForm
from .models import (
    Submission,
    QUESTION4_1,
)



def survey_view(request):
    if request.method == "POST":
        form = SurveyForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("survey:survey_thanks")
    else:
        form = SurveyForm()
    return render(request, "survey/form.html", {"form": form})

def file_to_data_uri(path):
    """
    تبدیل فایل محلی به data URI تا FullBleed
    نیازی به دسترسی HTTP به فایل نداشته باشد.
    """
    path = Path(path)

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


@login_required
def submission_pdf(request, pk):

    # فقط staff
    if not request.user.is_staff:
        return HttpResponseForbidden("دسترسی غیرمجاز")

    submission = get_object_or_404(
        Submission.objects.prefetch_related("devices"),
        pk=pk,
    )

    # --------------------------------------------------
    # انتخاب‌های سوالات
    # --------------------------------------------------

    device_choices = dict(QUESTION4_1)

    selected_equipment = [
        device_choices.get(
            int(code),
            f"کد نامشخص: {code}",
        )
        for code in (submission.s4_q1 or [])
    ]

    # --------------------------------------------------
    # سوالات بخش 2
    # --------------------------------------------------

    questions = [
        {
            "number": 1,
            "question": Submission._meta.get_field("s2_q1").verbose_name,
            "answer": submission.get_s2_q1_display(),
        },
        {
            "number": 2,
            "question": Submission._meta.get_field("s2_q2").verbose_name,
            "answer": submission.get_s2_q2_display(),
        },
        {
            "number": 3,
            "question": Submission._meta.get_field("s2_q3").verbose_name,
            "answer": submission.get_s2_q3_display(),
        },
        {
            "number": 4,
            "question": Submission._meta.get_field("s2_q4").verbose_name,
            "answer": submission.get_s2_q4_display(),
        },
        {
            "number": 5,
            "question": Submission._meta.get_field("s2_q5").verbose_name,
            "answer": submission.get_s2_q5_display(),
        },
    ]

    # --------------------------------------------------
    # سوالات بخش 4
    # --------------------------------------------------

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

    # --------------------------------------------------
    # مسیر فایلها
    # --------------------------------------------------

    static_dir = Path(settings.BASE_DIR) / "static" / "survey"

    fanpaya_logo = file_to_data_uri(static_dir / "img" / "fanpaya.png")

    pakimen_logo = file_to_data_uri(static_dir / "img" / "pakimen.ico")

    # --------------------------------------------------
    # HTML
    # --------------------------------------------------

    context = {
        "submission": submission,
        "questions": questions,
        "section4_questions": section4_questions,
        "selected_equipment": selected_equipment,
        "devices": submission.devices.all(),
        "fanpaya_logo": fanpaya_logo,
        "pakimen_logo": pakimen_logo,
    }

    html = render_to_string(
        "survey/submission_pdf.html",
        context,
    )

    # --------------------------------------------------
    # CSS
    # --------------------------------------------------

    css = """
@page {
    size: A4;
    margin: 8mm 10mm 8mm 10mm;
}

html {
    direction: rtl;
}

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

* {
    box-sizing: border-box;
}


/* ==================================================
   HEADER
================================================== */

.page-header {
    display: flex;
    align-items: center;
    justify-content: space-between;

    min-height: 55px;

    border-bottom: 1.5px solid #333;

    padding: 0 3px 6px;
    margin-bottom: 9px;
}

.page-header h1 {
    margin: 0;
    font-size: 18pt;
    font-weight: 700;
    text-align: center;
}

.logo {
    width: 52px;
    height: 52px;
    object-fit: contain;
}


/* ==================================================
   اطلاعات فردی / اطلاعات مرکز
================================================== */

.info-section {
    border: 1px solid #d8d8d8;
    border-radius: 5px;

    margin-bottom: 7px;

    overflow: hidden;

    break-inside: avoid;
}

.section-heading {
    font-size: 9.8pt;
    font-weight: 700;

    background: #f0f0f0;

    border-right: 4px solid #555;

    padding: 4px 8px;

    margin: 0;
}

.info-grid {
    display: grid;

    grid-template-columns: 1fr 1fr;

    column-gap: 30px;
    row-gap: 0;

    padding: 5px 9px;
}

.info-item {
    min-height: 22px;

    padding: 2px 0;

    font-size: 8pt;

    border-bottom: 1px solid #ededed;
}

.info-item:nth-last-child(-n+2) {
    border-bottom: none;
}

.info-label {
    font-weight: 700;
    margin-left: 5px;
}

.info-value {
    color: #333;
}


/* ==================================================
   بخش‌های اصلی
================================================== */

.section {
    margin-bottom: 7px;

    break-inside: avoid;
}

.section-body {
    padding: 5px 8px;
}


/* ==================================================
   سؤال‌ها
================================================== */

.question {
    padding: 4px 0 5px;

    break-inside: avoid;

    border-bottom: 1px solid #e1e1e1;
}

.question:last-child {
    border-bottom: none;
    padding-bottom: 2px;
}

.q-row {
    display: flex;
    align-items: flex-start;

    gap: 7px;
}

.q-number {
    min-width: 17px;

    font-weight: 700;

    font-size: 8.2pt;
}

.q-content {
    flex: 1;
    min-width: 0;
}

.q-text {
    font-weight: 700;

    font-size: 8pt;

    line-height: 1.45;

    margin-bottom: 2px;
}

.answer {
    color: #333;

    padding-right: 7px;

    font-size: 8pt;

    line-height: 1.4;
}

.answer::before {
    content: "پاسخ: ";
    font-weight: 700;
}


/* ==================================================
   گزینه‌های چندتایی
================================================== */

.multiple-answer::before {
    content: "";
}

.answer-grid {
    display: grid;

    grid-template-columns: 1fr 1fr;

    column-gap: 20px;

    row-gap: 2px;

    margin-top: 2px;
}

.answer-option {
    padding: 1px 0;

    position: relative;

    padding-right: 10px;
}

.answer-option::before {
    content: "•";

    position: absolute;

    right: 0;
}


/* ==================================================
   سؤال اولیه تجهیزات
================================================== */

.intro-question {
    font-weight: 700;

    font-size: 8pt;

    line-height: 1.45;

    margin-bottom: 5px;
}


/* ==================================================
   جدول تجهیزات
================================================== */

.devices {
    width: 100%;
    border-collapse: collapse;
    font-size: 7.8pt;
    table-layout: fixed;
}

.devices th,
.devices td {
    border-bottom: 1px solid #ddd;
    padding: 2px 7px;
    text-align: right;
}

.devices th {
    background: #f0f0f0;
    font-weight: 700;
    border-top: 1px solid #ddd;
}

/* ستون تعداد */
.devices th:last-child,
.devices td:last-child {
    width: 70px;
    text-align: center;
    vertical-align: middle;
}
.devices th:first-child,
.devices td:first-child {
    width: auto;
}

.devices tbody tr:last-child td {
    border-bottom: none;
}


/* ==================================================
   پیشنهادات
================================================== */

.suggestions {
    border: 1px solid #ddd;

    border-radius: 4px;

    padding: 5px 8px;

    font-size: 8pt;

    line-height: 1.5;

    min-height: 32px;

    white-space: pre-wrap;
}


/* ==================================================
   Footer
================================================== */

.footer {
    margin-top: 5px;

    padding-top: 4px;

    border-top: 1px solid #ddd;

    text-align: center;

    color: #777;

    font-size: 6.5pt;
}


/* ==================================================
   LTR
================================================== */

.ltr {
    direction: ltr;

    unicode-bidi: embed;
}

strong {
    font-weight: 700;
}
"""

    fonts_dir = Path(settings.BASE_DIR) / "static" / "survey" / "fonts"

    regular_font = fonts_dir / "Vazirmatn-Regular.ttf"
    bold_font = fonts_dir / "Vazirmatn-Bold.ttf"

    font_files = []

    if regular_font.exists():
        font_files.append(str(regular_font))

    if bold_font.exists():
        font_files.append(str(bold_font))

    # --------------------------------------------------
    # ساخت PDF
    # --------------------------------------------------

    engine = fullbleed.PdfEngine(
        page_width="210mm",
        page_height="297mm",
        margin="0mm",
        font_files=font_files,
        document_lang="fa",
        document_title=f"پرسشنامه - {submission.first_name} {submission.last_name}",
    )

    pdf = engine.render_pdf(
        html,
        css,
    )

    # --------------------------------------------------
    # Response
    # --------------------------------------------------

    filename = (
        f"submission-{submission.pk}-"
        f"{submission.first_name}-"
        f"{submission.last_name}.pdf"
    )

    response = HttpResponse(
        pdf,
        content_type="application/pdf",
    )

    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    return response
