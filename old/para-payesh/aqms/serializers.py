from rest_framework import serializers

class AQMSserializer(serializers.Serializer):
    ccreated_datetime = serializers.DateTimeField()
    device_id = serializers.IntegerField()
    stateid = serializers.IntegerField(required=False, allow_null=True) 
    regionid = serializers.IntegerField(required=False, allow_null=True)
    o3 = serializers.FloatField(required=False, allow_null=True)
    so2 = serializers.FloatField(required=False, allow_null=True)
    no2 = serializers.FloatField(required=False, allow_null=True) 
    co = serializers.FloatField(required=False, allow_null=True) 
    pm10 =serializers.FloatField(required=False, allow_null=True) 
    pm25 =serializers.FloatField(required=False, allow_null=True)
    aqi = serializers.FloatField(required=False, allow_null=True) 
    regionname = serializers.CharField(required=False, allow_null=True)
    statename = serializers.CharField(required=False, allow_null=True)
    stationname = serializers.CharField(required=False, allow_null=True)
    pollutant =serializers.CharField(required=False, allow_null=True)
    lat= serializers.FloatField(required=False, allow_null=True)
    long = serializers.FloatField(required=False, allow_null=True) 
    

class AQMSexcelserializer(serializers.Serializer):
    ccreated_datetime = serializers.DateTimeField()
    so2 = serializers.FloatField(required=False, allow_null=True)
    no2 = serializers.FloatField(required=False, allow_null=True) 
    o3 = serializers.FloatField(required=False, allow_null=True)
    co = serializers.FloatField(required=False, allow_null=True) 
    pm10 =serializers.FloatField(required=False, allow_null=True) 
    pm25 =serializers.FloatField(required=False, allow_null=True)
    aqi = serializers.FloatField(required=False, allow_null=True) 
    pollutant =serializers.CharField(required=False, allow_null=True) 
    lat= serializers.FloatField(required=False, allow_null=True)
    long = serializers.FloatField(required=False, allow_null=True) 
    
