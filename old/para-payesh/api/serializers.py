from rest_framework import serializers
from payesh.models import *
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from paraPayesh.AQICalculator import AQICalculator
from jalali_date import datetime2jalali

class QueryParamSerializer(serializers.Serializer):
    datetime_range_before = serializers.DateTimeField()
    datetime_range_after = serializers.DateTimeField()
    device = serializers.CharField(max_length=12)
    device_id = serializers.IntegerField()
    
class RoundedFloatField(serializers.FloatField):
    def __init__(self, *args, places=2, **kwargs):
        self.places = places
        super().__init__(*args, **kwargs)

    def to_representation(self, value):
        if value is None:
            return None
        return round(float(value), self.places)
class MultiGasSerializer(serializers.Serializer):
    created_datetime = serializers.DateTimeField(source="bucket")
    nh3= serializers.IntegerField(required=False)
    voc= serializers.IntegerField(required=False)
   
    # class Meta:
    #     model = MultiGas
    #     fields = '__all__'
    
    # def get_created_datetime(self,obj):
    #     return obj.created_datetime.strftime("%Y-%m-%d %H:%M:00")

class MultiGasExcelSerializer(MultiGasSerializer):
    created_datetime = serializers.SerializerMethodField()
    
    # class Meta:
    #     model = MultiGas
    #     fields = ['created_datetime','nh3','voc']
    
    def get_created_datetime(self,obj):
        dt = datetime2jalali(obj["bucket"])
        return dt.strftime("%Y-%m-%d %H:%M:00")
        
class EstesnaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Estesna
        fields = '__all__'
        
class Weatherserializer(serializers.Serializer) :
    device_id = serializers.IntegerField()
    created_datetime = serializers.DateTimeField()
    temperature_max= serializers.FloatField()
    temperature_min= serializers.FloatField()
    humidity_avg = serializers.FloatField() 
    

class Testserializer(serializers.Serializer):
    device = serializers.CharField(max_length=12)
    device_id = serializers.IntegerField()
    created_datetime = serializers.DateTimeField()
    pm10= serializers.FloatField(required=False)
    pm25= serializers.FloatField(required=False)
    so2 = serializers.FloatField(required=False)
    no2= serializers.FloatField(required=False)
    o3= serializers.FloatField(required=False)
    co= serializers.FloatField(required=False)
    no= serializers.FloatField(required=False)
    o2= serializers.FloatField(required=False)
    h2s= serializers.FloatField(required=False)
    flow= serializers.FloatField(required=False)
    dust= serializers.FloatField(required=False)
    amb= serializers.FloatField(required=False)
    solar_radiation= serializers.FloatField(required=False)
    rain= serializers.FloatField(required=False)
    snow = serializers.FloatField(required=False)
    evaporation= serializers.FloatField(required=False)
    wind_speed= serializers.FloatField(required=False)
    wind_direction= serializers.FloatField(required=False)
    soil_temperature= serializers.FloatField(required=False)
    soil_moisture= serializers.FloatField(required=False)
    temperature= serializers.FloatField(required=False)
    humidity = serializers.FloatField(required=False) 
    SO2AQI = serializers.SerializerMethodField()
    NO2AQI = serializers.SerializerMethodField()
    O3AQI = serializers.SerializerMethodField()
    COAQI = serializers.SerializerMethodField()
    PM10AQI = serializers.SerializerMethodField()
    AQI = serializers.SerializerMethodField()
    PM25AQI = serializers.SerializerMethodField()
    mainPollutant = serializers.SerializerMethodField()
    
    device_list = ['OSPL', 'OPSGA', 'KITHAVA']
    
    
    
    def get_COAQI(self, obj):
        if obj['co'] is None or obj['device'] in self.device_list:
            return None
        co_float = float(obj['co'])
        return round(AQICalculator.CO(co_float), 2)

    def get_O3AQI(self, obj):
        if obj['o3'] is None or obj['device'] in self.device_list:
            return None
        o3_float = float(obj['o3'])
        return round(AQICalculator.O3(o3_float), 2)

    def get_NO2AQI(self, obj):
        if obj['no2'] is None or obj['device'] in self.device_list:
            return None
        no2_float = float(obj['no2'])
        return round(AQICalculator.NO2(no2_float), 2)

    def get_SO2AQI(self, obj):
        if obj['so2'] is None or obj['device'] in self.device_list:
            return None
        so2_float = float(obj['so2'])
        return round(AQICalculator.SO2(so2_float), 2)

    def get_PM25AQI(self, obj):
        if obj['pm25'] is None or obj['device'] in self.device_list:
            return None
        pm25_float = float(obj['pm25'])
        return round(AQICalculator.PM25(pm25_float), 2)

    def get_PM10AQI(self, obj):
        if obj['pm10'] is None or obj['device'] in self.device_list:
            return None
        pm10_float = float(obj['pm10'])
        return round(AQICalculator.PM10(pm10_float), 2)

    def get_AQI(self, obj):
        if obj['device'] in self.device_list :
            return None
        pm10_aqi = self.get_PM10AQI(obj)
        pm25_aqi = self.get_PM25AQI(obj)
        so2_aqi = self.get_SO2AQI(obj)
        no2_aqi = self.get_NO2AQI(obj)
        o3_aqi = self.get_O3AQI(obj)
        co_aqi = self.get_COAQI(obj)
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi] if aqi is not None]
        if obj['device'] == 'SAPA' :
            aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi] if aqi is not None]
            
        if not aqi_values:
            return None

        return max(aqi_values)

    def get_mainPollutant(self, obj):
        if obj['device'] in self.device_list :
            return None
        aqi = self.get_AQI(obj)
        if not aqi  or aqi == 0:
            return None
        if aqi == self.get_PM25AQI(obj):
            return "PM2.5"
        elif aqi == self.get_PM10AQI(obj):
            return "PM10"
        elif aqi == self.get_SO2AQI(obj):
            return "SO2"
        elif aqi == self.get_O3AQI(obj):
            return "O3"
        elif aqi == self.get_COAQI(obj):
            return "CO"
        elif aqi == self.get_NO2AQI(obj):
            return "NO2"
    

class OPSGAserializer(serializers.ModelSerializer):
    class Meta:
        model = Device_OPSGA
        fields = [
     
            "created_datetime",
            "device_id",
            "co",
            "no",
            "no2",
            "so2",
            "flow",
            "o2",
            
            

        ]
class OPSGAserializer_new(serializers.ModelSerializer):
    class Meta:
        model = Device_OPSGA_Abstract
        fields = [
     
            "ccreated_datetime",
            "device_id",
            "co",
            "no",
            "no2",
            "so2",
            "flow",
            "o2",
            "h2s",
            "dust",
            "amb",
            "temperature",
            "dust_norm"
            
        ]
        
class OPEDAserializer(serializers.ModelSerializer):
    class Meta:
        model = OPEDA_102
        fields = [
            "display_datetime",
            "idStation",
            "province",
            "city",
            "stationName",
            "tsp",
            "flow",
            "pressure",
            "device",
            "longitude",
            "latitude",
            "routeUrl",
            "created_datetime",

        ]

        
class TestBNZNserializer(serializers.ModelSerializer):
    class Meta:
        model = BNZN_101
        fields = [
         
            "idStation",
            "device",
            "B",
            "temp",
            "CO",
            "created_datetime",
            "press",
            "routeUrl"

        ]
        
class KITserializer(serializers.Serializer):
    device_id = serializers.IntegerField()
    device = serializers.IntegerField()
    ccreated_datetime = serializers.DateTimeField()
    pressure = serializers.FloatField() 
    spl = serializers.FloatField() 
    voc = serializers.FloatField() 
    
class KITserializer_test(serializers.Serializer):
    ccreated_datetime = serializers.DateTimeField()
    pressure = serializers.FloatField() 
    spl = serializers.FloatField() 
    voc = serializers.FloatField()     
    
        
        
class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self,attrs):
        data = super().validate(attrs)
        userr= self.user
        # Add extra responses here
        data['user'] = userr.username
        data['isCompany'] = Profile.objects.get(user=userr).is_company_member
        return data
        
        
class DeviceInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceInfo
        fields = [

            "device_id",
            "device",
            "is_kit",
            "is_test",
            "is_opm",
            "is_aqms",
            "aqms_id",
            "user",
            "province",
            "city",
            "stationName",
            "longitude",
            "latitude",
            "slug",
        ]
        
        
class SAPAserializer_new(serializers.ModelSerializer):
    class Meta:
        model = Device_SAPA_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "humidity",
            "temperature",
            "AQI",
            "COAQI",
            "O3AQI",
            "NO2AQI",
            "SO2AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant",
            # "dewPoint",
        ]
    def __init__(self, *args, **kwargs):
        # Call the parent constructor
        super().__init__(*args, **kwargs)
        
        # Check the context for the 'has_dewPoint' flag
        if int(self.context.get("granularity", 2)) == 1:
            self.fields["dewPoint"] = serializers.FloatField()


class OSPMserializer_new(serializers.ModelSerializer):
    class Meta:
        model = Device_OSPM_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "pm10",
            "pm25",
            "humidity",
            "temperature",
            "AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant",
            # "dewPoint",
        ]
    def __init__(self, *args, **kwargs):
        # Call the parent constructor
        super().__init__(*args, **kwargs)
        
        # Check the context for the 'has_dewPoint' flag
        if int(self.context.get("granularity", 2)) == 1:
            self.fields["dewPoint"] = serializers.FloatField()

class OSPMserializer_12(serializers.ModelSerializer):
    class Meta:
        model = Device_OSPM_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "pm10",
            "pm25",
            "AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant",
            # "dewPoint",
        ]
class SAPAserializer_12(serializers.ModelSerializer):
    class Meta:
        model = Device_SAPA_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "no2",
            "so2",
            "o3",
            "co",
            "pm10",
            "pm25",
            "AQI",
            "COAQI",
            "O3AQI",
            "NO2AQI",
            "SO2AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant",
            # "dewPoint",
        ]

class ESPSserializer_new(serializers.ModelSerializer):
    class Meta:
        model = Device_ESPS_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "pm10",
            "pm25",
            "humidity",
            "temperature",
            "AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant",
            # "dewPoint",
        ]
    def __init__(self, *args, **kwargs):
        # Call the parent constructor
        super().__init__(*args, **kwargs)
        
        # Check the context for the 'has_dewPoint' flag
        if int(self.context.get("granularity", 2)) == 1:
            self.fields["dewPoint"] = serializers.FloatField()
        
class SATAserializer_new(serializers.ModelSerializer):
    class Meta:
        model = Device_SATA_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "humidity",
            "temperature",
            "AQI",
            "COAQI",
            "O3AQI",
            "NO2AQI",
            "SO2AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant",
            "tvoc",
            "winddirection",
            "windspeed",
            "spl",
            "pressure",
            "COAQI",
            "O3AQI",
            "NO2AQI",
            "SO2AQI",
            "PM25AQI",
            "PM10AQI",
            # "dewPoint",
        
        ]
    def __init__(self, *args, **kwargs):
        # Call the parent constructor
        super().__init__(*args, **kwargs)
        
        # Check the context for the 'has_dewPoint' flag
        if int(self.context.get("granularity", 2)) == 1:
            self.fields["dewPoint"] = serializers.FloatField()
            
class SATA2serializer_new(serializers.ModelSerializer):
    class Meta:
        model = Device_SATA2_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "solar_radiation",
            "temperature",
            "humidity",
            "rain",
            "snow",
            "evaporation",
            "wind_speed",
            "wind_direction",
            "soil_temperature",
            "soil_moisture",
        
        ]
    
class OSPLserializer_new(serializers.ModelSerializer):
    class Meta:
        model = Device_OSPL_Abstract
        fields = [
            "ccreated_datetime",
            "device_id",
            "spl",
            "pressure_amb",
            "temperature",
            "humidity",
            # "dewPoint",
            
        ]
    def __init__(self, *args, **kwargs):
        # Call the parent constructor
        super().__init__(*args, **kwargs)
        
        # Check the context for the 'has_dewPoint' flag
        if int(self.context.get("granularity", 2)) == 1:
            self.fields["dewPoint"] = serializers.FloatField()
        
class LEQserializer(serializers.Serializer):
    
    ccreated_datetime = serializers.DateTimeField()
    device_id = serializers.IntegerField()
    temperature_max= serializers.FloatField(required=False, allow_null=True)
    temperature_min= serializers.FloatField(required=False, allow_null=True)
    humidity_avg = serializers.FloatField(required=False, allow_null=True) 
    pressure_amb_avg =serializers.FloatField(required=False, allow_null=True) 
    leq =serializers.FloatField(required=False, allow_null=True) 
    leq_min =serializers.FloatField(required=False, allow_null=True)
    leq_max =serializers.FloatField(required=False, allow_null=True)
    
class LEQserializer_excel(serializers.Serializer):
    
    ccreated_datetime = serializers.DateTimeField()
    device_id = serializers.IntegerField()
    leq =serializers.FloatField(required=False, allow_null=True)
    leq_min =serializers.FloatField(required=False, allow_null=True)
    leq_max =serializers.FloatField(required=False, allow_null=True)

        
class SAPAserializer(serializers.ModelSerializer):
    class Meta:
        model = Device_SAPA
        fields = [
            "created_datetime",
            # "device_id",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "humidity",
            "temperature",
            "AQI",
            "COAQI",
            "O3AQI",
            "NO2AQI",
            "SO2AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant"
        ]


class OSPMserializer(serializers.ModelSerializer):
    class Meta:
        model = Device_OSPM
        fields = [
            "created_datetime",
            # "device_id",
            "pm10",
            "pm25",
            "humidity",
            "temperature",
            "AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant"
        ]


class ESPSserializer(serializers.ModelSerializer):
    class Meta:
        model = Device_ESPS
        fields = [
            "created_datetime",
            # "device_id",
            "pm10",
            "pm25",
            "humidity",
            "temperature",
            "AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant"
        ]
        
class SATAserializer(serializers.ModelSerializer):
    class Meta:
        model = Device_SATA
        fields = [
            "created_datetime",
            # "device_id",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "humidity",
            "temperature",
            "AQI",
            "COAQI",
            "O3AQI",
            "NO2AQI",
            "SO2AQI",
            "PM25AQI",
            "PM10AQI",
            "mainPollutant",
            "tvoc",
            "winddirection",
            "windspeed",
            "spl",
            "pressure",
            "COAQI",
            "O3AQI",
            "NO2AQI",
            "SO2AQI",
            "PM25AQI",
            "PM10AQI",
        
        ]
        
class OSPLserializer(serializers.ModelSerializer):
    class Meta:
        model = Device_OSPL
        fields = [
            "created_datetime",
            # "device_id",
            "spl",
            "pressure_amb",
            "humidity",
            "temperature"
        ]
        
        
class SAPAserializer_excel_3minutes(serializers.ModelSerializer):
    class Meta:
        model = Device_SAPA_Abstract
        fields = [
            "ccreated_datetime",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "humidity",
            "temperature",
            "AQI",
            "mainPollutant"
        ]


class OSPMserializer_excel_3minutes(serializers.ModelSerializer):
    class Meta:
        model = Device_OSPM_Abstract
        fields = [
            "ccreated_datetime",
            "pm10",
            "pm25",
            "humidity",
            "temperature",
            "AQI",
            "mainPollutant"
        ]


class ESPSserializer_excel_3minutes(serializers.ModelSerializer):
    class Meta:
        model = Device_ESPS_Abstract
        fields = [
            "ccreated_datetime",
            "pm10",
            "pm25",
            "pressure",
            "humidity",
            "temperature",
            "AQI",
            "mainPollutant"
        ]
        
class SATAserializer_excel_3minutes(serializers.ModelSerializer):
    class Meta:
        model = Device_SATA_Abstract
        fields = [
            "ccreated_datetime",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "humidity",
            "temperature",
            "AQI",
            "mainPollutant",
            "tvoc",
            "winddirection",
            "windspeed",
            "spl",
            "pressure",
          
        
        ]


class SAPAserializer_excel_hourly(serializers.ModelSerializer):
    class Meta:
        model = Device_SAPA_Abstract
        fields = [
            "ccreated_datetime",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "AQI",
            "mainPollutant",
          
        ]


class OSPMserializer_excel_hourly(serializers.ModelSerializer):
    class Meta:
        model = Device_OSPM_Abstract
        fields = [
            "ccreated_datetime",
            "pm10",
            "pm25",
            "AQI",
            "mainPollutant"
        ]


class ESPSserializer_excel_hourly(serializers.ModelSerializer):
    class Meta:
        model = Device_ESPS_Abstract
        fields = [
            "ccreated_datetime",
            "pm10",
            "pm25",
            "pressure",
            "AQI",
            "mainPollutant"
        ]
        
class SATAserializer_excel_hourly(serializers.ModelSerializer):
    class Meta:
        model = Device_SATA_Abstract
        fields = [
            "ccreated_datetime",
            "no2",
            "so2",
            "o3",
            "pm10",
            "pm25",
            "co",
            "AQI",
            "mainPollutant"
        
        ]      