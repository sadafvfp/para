from rest_framework import serializers
from .models import *

class TestSensorDataSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestSensorData
        fields = '__all__'
        
class PHmeterSerializer(serializers.ModelSerializer):
    class Meta:
        model = PHmeter
        fields =['ph','ph_min','ph_max','ph_avg','device_id','temperature','temperature_min','temperature_max','temperature_avg','error_code']
        
class OSPLC1Serializer(serializers.ModelSerializer):
    class Meta:
        model = OSPLC1
        fields = '__all__'
               

class EstesnaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Estesna
        fields = '__all__'
    
class WeightingFactorsSerializer(serializers.ModelSerializer):
    class Meta:
        model = WeightingFactors
        fields = [
            "pm10",
            "pm25",
            "so2",
            "no2",
            "o3",
            "co",
            "checksum"
            ]