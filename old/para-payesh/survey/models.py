from django.db import models
from django.utils.safestring import mark_safe

# Create your models here.
from django.core.validators import RegexValidator
from django.db import models

# def opts(n, prefix="گزینه"):
#     """Placeholder options: TODO replace with real option texts."""
#     return [(i, f"{prefix} {i}") for i in range(1, n + 1)]


QUESTION2_1 = [
    (1, "کمتر از 6 ماه"),
    (2, " شش ماه تا یکسال"),
    (3, "بیش از یکسال"),
    (4, "تاکنون کالیبر نشده بود"),
    (5, "اطلاع دقیقی ندارم"),
]
QUESTION2_2 = [
    (1, "بسیار مطلوب"),
    (2, "مطلوب"),
    (3, "متوسط"),
    (4, "ضعیف"),
    (5, "بسیار ضعیف"),
]

QUESTION2_3 = [
    (1, "بله"),
    (2, "خیر"),
    (3, "تنها در صورت تایید صحت عملکرد و کالیبراسیون معتبر"),
    (4, "اطلاعی ندارم"),
]
QUESTION2_4 = [
    (1, "صحت عملکرد سنسورها"),
    (2, "کالیبراسیون دوره ای"),
    (3, "شرایط محیطی و نحوه صحیح اندازه گیری"),
    (4, "نگهداری و سرویس مناسب"),
    (5, "همه موارد"),
]
QUESTION2_5 = [
    (1, "برنامه مشخص کالیبراسیون دوره ای"),
    (2, "بررسی عملکرد تجهیزات"),
    (3, "مقایسه نتایج با تجهیزات مرجع"),
    (4, "بررسی و تایید توسط کارشناس فنی"),
    (5, "برنامه مشخصی وجود ندارد"),
]

QUESTION4_1 = [
    (1, "دیتالاگر دما و رطوبت"),
    (2, "غبارسنج و ذرات معلق"),
    (3, "گاز سنج و آنالایزر گازها"),
    (4, "صداسنج"),
    (5, "بادسنج"),
    (6, "پمپ نمونه برداری فردی و محیطی"),
    (7, "مانومتر و فشارسنج تفاضلی"),
]

QUESTION4_2 = [
    (1, "بله، در اولین فرصت"),
    (2, "بله، در صورت اعلام شرایط خدمات"),
    (3, "احتمالا در آینده"),
    (4, "نیازی نداریم"),
]
PROVINCES = [
    "آذربایجان شرقی",
    "آذربایجان غربی",
    "اردبیل",
    "اصفهان",
    "البرز",
    "ایلام",
    "بوشهر",
    "تهران",
    "چهارمحال و بختیاری",
    "خراسان جنوبی",
    "خراسان رضوی",
    "خراسان شمالی",
    "خوزستان",
    "زنجان",
    "سمنان",
    "سیستان و بلوچستان",
    "فارس",
    "قزوین",
    "قم",
    "کردستان",
    "کرمان",
    "کرمانشاه",
    "کهگیلویه و بویراحمد",
    "گلستان",
    "گیلان",
    "لرستان",
    "مازندران",
    "مرکزی",
    "هرمزگان",
    "همدان",
    "یزد",
]
STATE_CHOICES = [(p, p) for p in PROVINCES]


DEVICES = [
    "دیتالاگر دما و رطوبت",
    "غبارسنج و ذرات معلق",
    "گاز سنج و آنالایزر گازها",
    "صداسنج",
    "بادسنج",
    "پمپ نمونه برداری فردی و محیطی",
    "مانومتر و فشارسنج تفاضلی",
    "سایر تجهیزات",
]

phone_validator = RegexValidator(
    r"^(\+98|0)?9\d{9}$", "شماره موبایل معتبر نیست (مثال: 09123456789)."
)


class Submission(models.Model):
    # بخش ۱ - اطلاعات فردی
    first_name = models.CharField("نام", max_length=100)
    last_name = models.CharField("نام خانوادگی", max_length=100)
    email = models.EmailField("ایمیل", blank=True, null=True)
    phone_number = models.CharField(
        "شماره تلفن همراه", max_length=15, validators=[phone_validator]
    )

    # بخش ۱ - اطلاعات مرکز
    state = models.CharField("استان", max_length=50, choices=STATE_CHOICES)
    center_name = models.CharField("نام مرکز", max_length=200)
    job_position = models.CharField("سمت شغلی", max_length=150)

    # بخش ۲
    s2_q1 = models.PositiveSmallIntegerField(
        "پیش از اجرای طرح اخیر، آخرین مرتبه چه زمانی دستگاه WBGT خود را کالیبر کردید؟",
        choices=QUESTION2_1,
    )
    s2_q2 = models.PositiveSmallIntegerField(
        "کیفیت خدمات ارائه شده در این طرح را چگونه ارزیابی می کنید؟",
        choices=QUESTION2_2,
    )
    s2_q3 = models.PositiveSmallIntegerField(
        "آیا به نظر شما روشن بودن دستگاه و نمایش اعداد در محدوده قابل انتظار، به تنهایی نشان دهنده صحت عملکرد آن است؟",
        choices=QUESTION2_3,
    )
    s2_q4 = models.PositiveSmallIntegerField(
        "به نظر شما کدام عامل بیشترین تاثیر را بر اعتبار نتایج اندازه گیری عوامل محیط کار دارد؟",
        choices=QUESTION2_4,
    )
    s2_q5 = models.PositiveSmallIntegerField(
        "در مجموعه شما چه ساز و کاری برای اطمینان از صحت عملکرد تجهیزات اندازه گیری وجود دارد؟",
        choices=QUESTION2_5,
    )

    # بخش ۴

    s4_q1 = models.JSONField(
        "در حال حاضر کدام یک از تجهیزات مجموعه شما نیازمند کالیبراسیون، تعمیر، سرویس یا بررسی فنی هستند؟",
        # choices=QUESTION4_1,
        default=list,
        help_text=mark_safe(
            "<strong>راهنمای کد تجهیزات:</strong><br>"
            "1: دیتالاگر دما و رطوبت<br>"
            "2: غبارسنج و ذرات معلق<br>"
            "3: گازسنج و آنالایزر گازها<br>"
            "4: صداسنج<br>"
            "5: بادسنج<br>"
            "6: پمپ نمونه‌برداری فردی و محیطی<br>"
            "7: مانومتر و فشارسنج تفاضلی"
        ),
    )
    s4_q2 = models.PositiveSmallIntegerField(
        "آیا تمایل دارید سایر تجهیزات اندازه گیری شما نیز جهت دریافت خدمات کالیبراسیون، تعمیر و سرویس به شرکت پاک ایمن یکتای شهر ارسال شوند؟",
        choices=QUESTION4_2,
    )

    # بخش ۵
    suggestions = models.TextField(
        "چه پیشنهاد یا انتظاری برای بهبود خدمات کالیبراسیون و تعمیر تجهیزات دارید؟",
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField("تاریخ ثبت", auto_now_add=True)

    class Meta:
        verbose_name = "پرسشنامه"
        verbose_name_plural = "پرسشنامه‌ها"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.first_name} {self.last_name} - {self.center_name}"


class DeviceCount(models.Model):
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name="devices"
    )
    device_name = models.CharField("نام دستگاه", max_length=150)
    count = models.PositiveIntegerField("تعداد", default=0)

    class Meta:
        verbose_name = "تعداد دستگاه"
        verbose_name_plural = "تعداد دستگاه‌ها"

    def __str__(self):
        return f"{self.device_name}: {self.count}"
