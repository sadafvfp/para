from django.db import models
from django.utils.translation import gettext_lazy as _


class DeviceStatus(models.IntegerChoices):
    PRODUCTION = 0, _("Production")
    TEST = 1, _("Test")
    DEACTIVATED = 2, _("Deactivated")


class DataStatus(models.IntegerChoices):
    PRODUCTION = 0, _("Production")
    TEST = 1, _("Test")
    SUSPICIOUS = 2, _("Suspicious")


class Granularity(models.IntegerChoices):
    THREE_MINUTE = 0, _("Online")
    HOURLY = 1, _("Hourly")
    DAILY = 2, _("Daily")
    DAYTIME = 7, _("Daytime")
    TWELVE_HOURS = 12, _("12 Hours")
    DAILY_TEMPERATURE = 20, _("Daily Temperature")
    NIGHTTIME = 22, _("Nighttime")
    TWENTY_FOUR_HOURS = 24, _("24 Hours")
    THIRTY_MINUTE = 30, _("30 Minutes")


class DeviceCategory(models.TextChoices):
    AIR = "air", _("Air")
    SOUND = "sound", _("Sound")
    STACK = "stack", _("Stack")
    WEATHER = "weather", _("Weather")
    WATER = "water", _("Water")


class DeviceType(models.TextChoices):
    SAPA = "SAPA", "SAPA"
    OSPM = "OSPM", "OSPM"
    ESPS = "ESPS", "ESPS"
    SATA = "SATA", "SATA"
    OSPL = "OSPL", "OSPL"
    OSPLC1 = "OSPLC1", "OSPLC1"
    OPSGA = "OPSGA", "OPSGA"
    SATA2 = "SATA2", "SATA2"
    PHMETER = "PHMETER", "PHMETER"


class SubDeviceType(models.TextChoices):
    KIT = "KIT", "KIT"
    MULTI_GAS = "MULTI_GAS", "MULTI_GAS"


CATEGORY_BY_TYPE = {
    DeviceType.SAPA: DeviceCategory.AIR,
    DeviceType.OSPM: DeviceCategory.AIR,
    DeviceType.ESPS: DeviceCategory.AIR,
    DeviceType.SATA: DeviceCategory.AIR,
    DeviceType.OSPL: DeviceCategory.SOUND,
    DeviceType.OSPLC1: DeviceCategory.SOUND,
    DeviceType.OPSGA: DeviceCategory.STACK,
    DeviceType.SATA2: DeviceCategory.WEATHER,
    DeviceType.PHMETER: DeviceCategory.WATER,
}
assert set(CATEGORY_BY_TYPE) == set(DeviceType), "Every DeviceType needs a category"

TYPES_BY_CATEGORY = {cat: [] for cat in DeviceCategory}
for _device_type, _category in CATEGORY_BY_TYPE.items():
    TYPES_BY_CATEGORY[_category].append(_device_type.value)

CATEGORY_BY_SUB_TYPE = {
    SubDeviceType.KIT: DeviceCategory.AIR,
    SubDeviceType.MULTI_GAS: DeviceCategory.AIR,
}
assert set(CATEGORY_BY_SUB_TYPE) == set(
    SubDeviceType
), "Every SubDeviceType needs a category"


# Explicit 2-character username prefixes per DeviceType (never blindly slice,
# because multiple types share initial letters, e.g. SAPA/SATA/SATA2, OSPM/OSPL/OSPLC1).
STATION_TYPE_USERNAME_PREFIX = {
    DeviceType.SAPA: "SA",
    DeviceType.OSPM: "OS",
    DeviceType.SATA: "ST",
    DeviceType.ESPS: "ES",
    DeviceType.OSPL: "OL",
    DeviceType.OSPLC1: "OC",
    DeviceType.OPSGA: "OP",
    DeviceType.SATA2: "S2",
    DeviceType.PHMETER: "PH",
}
assert set(STATION_TYPE_USERNAME_PREFIX) == set(
    DeviceType
), "Every DeviceType needs an explicit username prefix"


class AccessScope(models.TextChoices):
    ALL = "all", _("All Stations")
    CATEGORY = "category", _("Category")
    DEVICE = "device", _("Specific Station")
    SUB_DEVICE = "sub_device", _("Specific Sub-Device")


class HistoricalAccessLevel(models.TextChoices):
    HISTORY_READ = "history_read", _("View Historical Data")
    HISTORY_EXPORT = "history_export", _("Export Historical Data")
    TEST_DATA_READ = "test_data_read", _("View Test & Suspicious Data")
