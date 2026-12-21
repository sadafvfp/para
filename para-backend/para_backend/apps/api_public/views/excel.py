from .history import (
    AirHistoryDailyListAPIView,
    AirHistoryHourlyListAPIView,
    AirHistoryNowCastListAPIView,
    AirHistoryOnlineListAPIView,
    AirHistoryRolling24hListAPIView,
)
from ..serializers.excel import (
    PublicAirConcentrationExcelSerializer,
    PublicAirExcelSerializer,
)
from para_backend.apps.export.renderer import FastXLSXRenderer, AQI_BANDS


class AirExcelBaseMixin:
    renderer_classes = (FastXLSXRenderer,)
    filename = "my_export.xlsx"
    pagination_class = None
    xlsx_use_labels = True
    excel_style = {
        "header": {"bg_color": "#0B5345"},
        "body": {
            "border": 1,
            "font_name": "Vazirmatn",
            "font_size": 11,
        },
    }

    def get_filename(self):
        return f"{self.device_info.slug}.xlsx"


class AirAQIExcelMixin(AirExcelBaseMixin):
    serializer_class = PublicAirExcelSerializer
    excel_legend = {
        "title": "راهنمای شاخص کیفیت هوا (AQI)",
        "rows": [
            ("0 - 50", "هوای پاک؛ آلودگی خطری ایجاد نمی‌کند", "#00E400", "#000000"),
            (
                "51 - 100",
                "قابل قبول؛ برای افراد بسیار حساس ممکن است کمی نگران‌کننده باشد",
                "#FFFF00",
                "#000000",
            ),
            ("101 - 150", "ناسالم برای گروه‌های حساس", "#FF7E00", "#000000"),
            ("151 - 200", "ناسالم برای عموم", "#FF0000", "#FFFFFF"),
            ("201 - 300", "بسیار ناسالم؛ هشدار سلامت برای همه", "#8F3F97", "#FFFFFF"),
            ("301+", "خطرناک؛ وضعیت اضطراری", "#7E0023", "#FFFFFF"),
        ],
    }
    excel_color_bands = {"aqi": AQI_BANDS}


class AirExcelOnlineListAPIView(AirExcelBaseMixin, AirHistoryOnlineListAPIView):
    serializer_class = PublicAirConcentrationExcelSerializer


class AirExcelHourlyListAPIView(AirExcelBaseMixin, AirHistoryHourlyListAPIView):
    serializer_class = PublicAirConcentrationExcelSerializer


class AirExcelDailyListAPIView(AirAQIExcelMixin, AirHistoryDailyListAPIView):
    pass


class AirExcelNowCastListAPIView(AirAQIExcelMixin, AirHistoryNowCastListAPIView):
    pass


class AirExcelRolling24hListAPIView(AirAQIExcelMixin, AirHistoryRolling24hListAPIView):
    pass
