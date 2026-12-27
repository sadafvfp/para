from para_backend.apps.device.models import DeviceCategory, DeviceType, SubDeviceType
from para_backend.apps.export.renderer import AQI_BANDS, FastXLSXRenderer
from ..serializers.excel import (
    PublicAirConcentrationExcelSerializer,
    PublicAirExcelSerializer,
    PublicKitExcelSerializer,
    PublicMultiGasExcelSerializer,
    PublicOSPLC1ExcelSerializer,
    PublicSATAConcentrationExcelSerializer,
    PublicSoundExcelSerializer,
    PublicStackExcelSerializer,
    PublicWaterExcelSerializer,
    PublicWeatherExcelSerializer,
)
from .history import (
    AirHistoryDailyListAPIView,
    AirHistoryHourlyListAPIView,
    AirHistoryNowCastListAPIView,
    AirHistoryOnlineListAPIView,
    AirHistoryRolling24hListAPIView,
    CategoryHistoryOnlineListAPIView,
    SoundHistoryDailyListAPIView,
    SoundHistoryDaytimeListAPIView,
    SoundHistoryHourlyListAPIView,
    SoundHistoryNighttimeListAPIView,
    SoundHistoryOnlineListAPIView,
    SoundHistoryThirtyMinListAPIView,
    StackHistoryHourlyListAPIView,
    StackHistoryOnlineListAPIView,
    SubDeviceHistoryOnlineListAPIView,
    WaterHistoryHourlyListAPIView,
    WaterHistoryOnlineListAPIView,
    WeatherHistoryHourlyListAPIView,
    WeatherHistoryOnlineListAPIView,
)


class ExcelExportBaseMixin:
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


# Backward-compatible alias
AirExcelBaseMixin = ExcelExportBaseMixin


class AirAQIExcelMixin(ExcelExportBaseMixin):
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


class CategoryExcelOnlineListAPIView(
    ExcelExportBaseMixin, CategoryHistoryOnlineListAPIView
):
    """Generic 3-minute Excel export across all 5 station categories."""

    def get_serializer_class(self):
        dev = self.device_info
        if dev is None or dev.category == DeviceCategory.AIR:
            if dev is not None and dev.device_type == DeviceType.SATA:
                return PublicSATAConcentrationExcelSerializer
            return PublicAirConcentrationExcelSerializer
        if dev.category == DeviceCategory.SOUND:
            if dev.device_type == DeviceType.OSPLC1:
                return PublicOSPLC1ExcelSerializer
            return PublicSoundExcelSerializer
        if dev.category == DeviceCategory.STACK:
            return PublicStackExcelSerializer
        if dev.category == DeviceCategory.WEATHER:
            return PublicWeatherExcelSerializer
        if dev.category == DeviceCategory.WATER:
            return PublicWaterExcelSerializer
        return PublicAirConcentrationExcelSerializer


# Air Excel exports
class AirExcelOnlineListAPIView(ExcelExportBaseMixin, AirHistoryOnlineListAPIView):
    serializer_class = PublicAirConcentrationExcelSerializer

    def get_serializer_class(self):
        if self.device_info and self.device_info.device_type == DeviceType.SATA:
            return PublicSATAConcentrationExcelSerializer
        return self.serializer_class


class AirExcelHourlyListAPIView(ExcelExportBaseMixin, AirHistoryHourlyListAPIView):
    serializer_class = PublicAirConcentrationExcelSerializer

    def get_serializer_class(self):
        if self.device_info and self.device_info.device_type == DeviceType.SATA:
            return PublicSATAConcentrationExcelSerializer
        return self.serializer_class


class AirExcelDailyListAPIView(AirAQIExcelMixin, AirHistoryDailyListAPIView):
    pass


class AirExcelNowCastListAPIView(AirAQIExcelMixin, AirHistoryNowCastListAPIView):
    pass


class AirExcelRolling24hListAPIView(AirAQIExcelMixin, AirHistoryRolling24hListAPIView):
    pass


# Sound Excel exports
class SoundExcelOnlineListAPIView(ExcelExportBaseMixin, SoundHistoryOnlineListAPIView):
    def get_serializer_class(self):
        if self.device_info and self.device_info.device_type == DeviceType.OSPLC1:
            return PublicOSPLC1ExcelSerializer
        return PublicSoundExcelSerializer


class SoundExcelThirtyMinListAPIView(
    ExcelExportBaseMixin, SoundHistoryThirtyMinListAPIView
):
    serializer_class = PublicSoundExcelSerializer


class SoundExcelHourlyListAPIView(ExcelExportBaseMixin, SoundHistoryHourlyListAPIView):
    serializer_class = PublicSoundExcelSerializer


class SoundExcelDaytimeListAPIView(
    ExcelExportBaseMixin, SoundHistoryDaytimeListAPIView
):
    serializer_class = PublicSoundExcelSerializer


class SoundExcelNighttimeListAPIView(
    ExcelExportBaseMixin, SoundHistoryNighttimeListAPIView
):
    serializer_class = PublicSoundExcelSerializer


class SoundExcelDailyListAPIView(ExcelExportBaseMixin, SoundHistoryDailyListAPIView):
    serializer_class = PublicSoundExcelSerializer


# Stack / Weather / Water Excel exports
class StackExcelOnlineListAPIView(ExcelExportBaseMixin, StackHistoryOnlineListAPIView):
    serializer_class = PublicStackExcelSerializer


class StackExcelHourlyListAPIView(ExcelExportBaseMixin, StackHistoryHourlyListAPIView):
    serializer_class = PublicStackExcelSerializer


class WeatherExcelOnlineListAPIView(
    ExcelExportBaseMixin, WeatherHistoryOnlineListAPIView
):
    serializer_class = PublicWeatherExcelSerializer


class WeatherExcelHourlyListAPIView(
    ExcelExportBaseMixin, WeatherHistoryHourlyListAPIView
):
    serializer_class = PublicWeatherExcelSerializer


class WaterExcelOnlineListAPIView(ExcelExportBaseMixin, WaterHistoryOnlineListAPIView):
    serializer_class = PublicWaterExcelSerializer


class WaterExcelHourlyListAPIView(ExcelExportBaseMixin, WaterHistoryHourlyListAPIView):
    serializer_class = PublicWaterExcelSerializer


# Sub-device Excel exports
class SubDeviceExcelOnlineListAPIView(
    ExcelExportBaseMixin, SubDeviceHistoryOnlineListAPIView
):
    def get_serializer_class(self):
        if self.device_info and self.device_info.device_type == SubDeviceType.MULTI_GAS:
            return PublicMultiGasExcelSerializer
        return PublicKitExcelSerializer

    def get_filename(self):
        return f"{self.device_info.parent.slug}-{self.device_info.device_type.lower()}.xlsx"
