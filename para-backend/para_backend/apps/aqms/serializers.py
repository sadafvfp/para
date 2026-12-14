from rest_framework import serializers
from custom.serializers.fields import RoundedFloatField, RoundedDateTimeField


class DataSerializer(serializers.Serializer):
    PM10 = RoundedFloatField(required=False)
    PM2_5 = RoundedFloatField(required=False)
    SO2 = RoundedFloatField(required=False)
    NO2 = RoundedFloatField(required=False)
    O3 = RoundedFloatField(required=False)
    CO = RoundedFloatField(required=False)
    Date = RoundedDateTimeField()

    def calculate_percent(self, value):
        if value:
            return 100
        return 0

    def to_representation(self, instance):
        data = super().to_representation(instance)

        for field in ["PM10", "PM2_5", "SO2", "NO2", "O3", "CO"]:
            value = data.get(field)

            if value is not None:
                data[f"{field}_Percent"] = self.calculate_percent(value)

        return data
