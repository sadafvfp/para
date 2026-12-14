from django.shortcuts import render

# Create your views here.

from rest_framework.response import Response
from django.db.models import Avg
from rest_framework.decorators import api_view,permission_classes,authentication_classes
from payesh.models import *
from .serializers import * 
import time
import json
from tv.models import *
from django.apps import apps
from datetime import datetime , timedelta
from django.http import HttpResponse ,  HttpResponseNotFound
import xlsx_streaming
from rest_framework.views import APIView
from django_jalali.db import models as jmodels
from rest_framework.generics import ListAPIView
from rest_framework.authentication import TokenAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.settings import api_settings
from rest_framework.permissions import IsAuthenticated
from paraPayesh.AQICalculator import AQICalculator
from django.db import connections, OperationalError
from django.http import JsonResponse
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.http import StreamingHttpResponse
from jalali_date import datetime2jalali
from rest_framework_simplejwt.views import TokenObtainPairView
import numpy as np
from django.db.models.functions import Lower
from django.utils.translation import activate
import locale
import math
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect,requires_csrf_token,ensure_csrf_cookie
from rest_framework import permissions
import jdatetime
from .permissions import GranularityPermission
from django_filters import rest_framework as filters
from urllib.parse import unquote

class TestOPSGAListView(ListAPIView):
    permission_classes = []
    authentication_classes=[]
    serializer_class = OPSGAserializer_new
    def get_queryset(self):
        device_id = int(self.request.GET.get("device_id"))
        sql = '''
            SELECT created_datetime as ccreated_datetime,* from device_opsga 
            where device_id = %s and EXTRACT(MICROSECONDS FROM created_datetime) > 0 
            ORDER BY created_datetime DESC
                
        '''
        with connections['default'].cursor() as cursor:
                cursor.execute(sql, [device_id])
                columns = [col[0] for col in cursor.description]
                results = [
                    dict(zip(columns, row))
                    for row in cursor.fetchall()
                ]
                return results
        
        
class EstesnaListView(ListAPIView):
    
    permission_classes = []
    authentication_classes=[]
    queryset = Estesna.objects.all().order_by("-created_datetime")
    serializer_class = EstesnaSerializer
    
    def get_queryset(self):
        # Get params from query string
        end_date_str = self.request.query_params.get("end_date")
        start_date_str = self.request.query_params.get("start_date")

        # Convert to datetime or set default
        try:
            end_date = datetime.fromisoformat(end_date_str) if end_date_str else datetime.now()
        except ValueError:
            end_date = datetime.now()

        try:
            start_date = datetime.fromisoformat(start_date_str) if start_date_str else end_date - timedelta(days=1)
        except ValueError:
            start_date = end_date - timedelta(days=1)

        return Estesna.objects.filter(
            created_datetime__range=(start_date, end_date)
        ).order_by("-created_datetime")
        
class MultiGasFilter(filters.FilterSet):
    datetime_range = filters.DateTimeFromToRangeFilter(field_name='created_datetime',lookup_expr='range')
    class Meta:
        model = MultiGas
        fields = ['device_id','device']
        
class MultiGasListView(ListAPIView):
    ignore_fields = {"id", "pk", "created_datetime", "device_id", "status_flag","device"}
    permission_classes = []
    authentication_classes=[]
    queryset = MultiGas.objects.all().order_by("-created_datetime")
    filter_backends=(filters.DjangoFilterBackend,)
    filterset_class =MultiGasFilter
    serializer_class = MultiGasSerializer
    def get_queryset(self):
        serializer = QueryParamSerializer(data=self.request.GET)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data
        start_date = validated_data["datetime_range_after"]
        end_date = validated_data["datetime_range_before"]
        device = validated_data["device"]
        device_id=validated_data["device_id"]
        queryset = MultiGas.timescale.filter(
            device_id=device_id,
            device=device,
            created_datetime__range=(
                start_date,
                end_date,
            ),
        ).time_bucket_gapfill(
            "created_datetime",
            "3 minutes",
            start=start_date,
            end=end_date,
        )

        # return queryset
        measurement_fields = {
            field.name for field in MultiGas._meta.fields
        } - self.ignore_fields
        annotations = {field: Interpolate(Avg(field)) for field in measurement_fields}
        return queryset.annotate(**annotations).order_by("bucket")
        
    
    
class MultiGasExcel(MultiGasListView):
 
    def get(self,request,*args, **kwargs):
        template = 'template_multigas.xlsx'
        qs = self.filter_queryset(self.get_queryset())
        def serialize(data):
            return [
                row.values()
                for row in MultiGasExcelSerializer(data, many=True).data
            ]
        with open(template, "rb") as template:
            stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50,serializer=serialize)

        response = StreamingHttpResponse(
                        stream,
                        content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
                    )
        response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
        return response
        
    
    # def get_queryset(self):
    #     # Get params from query string
    #     end_date_str = self.request.query_params.get("end_date")
    #     start_date_str = self.request.query_params.get("start_date")
    #     device_id=int(self.request.query_params.get("device_id"))

    #     # Convert to datetime or set default
    #     try:
    #         end_date = datetime.fromisoformat(end_date_str) if end_date_str else datetime.now()
    #     except ValueError:
    #         end_date = datetime.now()

    #     try:
    #         start_date = datetime.fromisoformat(start_date_str) if start_date_str else end_date - timedelta(days=1)
    #     except ValueError:
    #         start_date = end_date - timedelta(days=1)
        

    #     return MultiGas.objects.filter(
    #         created_datetime__range=(start_date, end_date),device_id=device_id
    #     ).order_by("-created_datetime")

class UserStatusView(APIView):
    authentication_classes = [JWTAuthentication,TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        data = {
            'is_staff': user.is_staff,
            'is_active': user.is_active,
            'is_superuser': user.is_superuser,
            'username': user.username,
            'iscompany':Profile.objects.get(user=user).is_company_member,
        }
        return Response(data)
class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

def COAQI(co):
        if  co:
            return round(AQICalculator.CO(float(co)), 2)
        else:
            return None
        

def O3AQI(o3):
        if  o3:
            return round(AQICalculator.O3(float(o3)), 2)
            
        else:
            return None
        

def NO2AQI(no2):
        if  no2:
            return round(AQICalculator.NO2(float(no2)), 2)
        else:
           return None
        

def SO2AQI(so2):
        if  so2:
            return None
        else:
            return round(AQICalculator.SO2(float(so2)), 2)

def PM25AQI(pm25):
        if  pm25:
            return round(AQICalculator.PM25(float(pm25)), 2)
        else:
            return None
        

def PM10AQI(pm10):
        if  pm10:
            return round(AQICalculator.PM10(float(pm10)), 2)
        else:
            return None
            
            
@api_view(["POST"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])        
def post_arshia(request):
    data = request.data
    return Response({
        "data":data
    })
        
 
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataAir_3minutes(request):
    raw_sql_query_1 = """
        select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id,so2, no2,o3,co,pm10,pm25,temperature,humidity from device_sapa where device_id = %s order by created_datetime desc limit 1
    """
    raw_sql_query_2 = """
        select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id ,pm10,pm25,temperature,humidity from device_ospm where device_id = %s order by created_datetime desc limit 1
    """
    raw_sql_query_3= """
        select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id ,pm10,pm25,temperature,humidity from device_esps where device_id = %s order by created_datetime desc limit 1
    """
    raw_sql_query_4= """
        select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id,so2,no2,o3,co,pm10,pm25,pressure,temperature,humidity,tvoc, spl,winddirection,windspeed from device_sata where device_id = %s order by created_datetime desc limit 1
    """

    list_sapa =[] 
    list_ospm = []
    list_esps = []
    list_sata = []
    
   
    try:
            for i in  DeviceInfo.objects.filter(device="SAPA").values_list("device_id",flat=True):
                try:
                    a=Device_SAPA_Abstract.objects.raw(raw_sql_query_1,[i])[0]
                    list_sapa.append(a)
         
                    
                except Exception as e:
                     continue


            for i in  DeviceInfo.objects.filter(device="OSPM").values_list("device_id",flat=True):
                try:
                    a=Device_OSPM_Abstract.objects.raw(raw_sql_query_2,[str(i)])[0]
                    list_ospm.append(a)
       
                except Exception:
                     continue

            
            for i in  DeviceInfo.objects.filter(device="ESPS").values_list("device_id",flat=True):
                try:
                    a=Device_ESPS_Abstract.objects.raw(raw_sql_query_3,[str(i)])[0]
                    list_esps.append(a)
           
                except Exception as e:
                     continue
                
            for i in  DeviceInfo.objects.filter(device="SATA").values_list("device_id",flat=True):
                try:
                    a=Device_SATA_Abstract.objects.raw(raw_sql_query_4,[str(i)])[0]
                    list_sata.append(a)
             
                    
                except Exception as e:
                     continue
            
 
    
            serialized_sapa= SAPAserializer_new(list_sapa,many=True)
            serialized_ospm= OSPMserializer_new(list_ospm,many=True)
            serialized_esps= ESPSserializer_new(list_esps,many=True)
            serialized_sata= SATAserializer_new(list_sata,many=True)
          

            
            return Response(
                {
                    "SAPA": serialized_sapa.data,
                    "OSPM": serialized_ospm.data,
                    "ESPS": serialized_esps.data,
                    "SATA": serialized_sata.data,
                }
            )
    except OperationalError as e:
        return Response('there is problem')
        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataSata2_3minutes(request):
   
    raw_sql_query_5 = """
        select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id,solar_radiation, temperature,humidity,rain,snow,evaporation,wind_speed,wind_direction,soil_temperature,soil_moisture from device_sata2 where device_id = %s order by created_datetime desc limit 1
    """
 
    list_sata2 = []
   
    try:
           
            for i in  DeviceInfo.objects.filter(device="SATA2").values_list("device_id",flat=True):
                try:
                    a=Device_SATA2_Abstract.objects.raw(raw_sql_query_5,[str(i)])[0]
                    list_sata2.append(a)
             
                    
                except Exception as e:
                     continue
 
    
            serialized_sata2= SATA2serializer_new(list_sata2,many=True)

            
            return Response(
                {
                    "SATA2":serialized_sata2.data
                }
            )
    except OperationalError as e:
        return Response('there is problem')
        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataWeather_daily(request):
    device = request.GET.get('device')
    ddevice = 'daily_average_temp_' + device
    device_id = int(request.GET.get('device_id'))
    raw_sql_query_1 = f"""
        select day as created_datetime,* from {ddevice} where device_id = %s order by day desc limit 1
    """
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(raw_sql_query_1,[device_id])
            row = cursor.fetchone()
            columns = [col[0] for col in cursor.description]
            
            # Convert rows (tuples) to dictionaries using the column names
            results = [dict(zip(columns, row))]
            
            serialized_test= Weatherserializer(results,many=True)

            
            return Response(
                {
                    "weather": serialized_test.data,
                }
            )
    except OperationalError as e:
        return Response('there is problem')
        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getTest_3minutes(request):
    raw_sql_query_1 = """
        select distinct on(device,device_id) * from device_test order by device,device_id,created_datetime desc
    """
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(raw_sql_query_1)
            rows = cursor.fetchall()
            columns = [col[0] for col in cursor.description]
            
            # Convert rows (tuples) to dictionaries using the column names
            results = [dict(zip(columns, row)) for row in rows]
            
            serialized_test= Testserializer(results,many=True)

            
            return Response(
                {
                    "Test": serialized_test.data,
                }
            )
    except OperationalError as e:
        return Response('there is problem')
        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataAir_12(request):
    
    raw_sql_query_1 = """
    SELECT distinct on (device_id)
    created_datetime + interval '1 hour' as ccreated_datetime,*
    FROM device_sapa12
    order by device_id desc,created_datetime desc
    """
    
    raw_sql_query_2 = """
    SELECT distinct on (device_id)
    created_datetime + interval '1 hour' as ccreated_datetime,*
    FROM device_ospm12
    order by device_id desc,created_datetime desc
    """
    
    raw_sql_query_3 = """
    SELECT distinct on (device_id)
    created_datetime + interval '1 hour' as ccreated_datetime,*
    FROM device_esps12
    order by device_id desc,created_datetime desc
    """
    

    try:
        list_sapa= Device_SAPA_Abstract.objects.raw(raw_sql_query_1)
        list_ospm = Device_OSPM_Abstract.objects.raw(raw_sql_query_2)
        list_esps = Device_OSPM_Abstract.objects.raw(raw_sql_query_3)
        # list_sata = Device_OSPM_Abstract.objects.raw(raw_sql_query_4)
        
        serialized_sapa= SAPAserializer_12(list_sapa,many=True)
        serialized_ospm= OSPMserializer_12(list_ospm,many=True)
        serialized_esps= OSPMserializer_12(list_esps,many=True)
        # serialized_sata= OSPMserializer_12(list_sata,many=True)
        
        return Response(
                {
                    "SAPA": serialized_sapa.data,
                    "OSPM": serialized_ospm.data,
                    "ESPS": serialized_esps.data,
                    # "SATA": serialized_sata.data,
                }
            )
        
    except Exception as e:
        return Response('there is problem')

@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataAir_24(request):
    
    raw_sql_query_1 = """
    SELECT distinct on (device_id)
    created_datetime + interval '1 hour' as ccreated_datetime,*
    FROM device_sapa24
    order by device_id desc,created_datetime desc
    """
    
    raw_sql_query_2 = """
    SELECT distinct on (device_id)
    created_datetime + interval '1 hour' as ccreated_datetime,*
    FROM device_ospm24
    order by device_id desc,created_datetime desc
    """
    
    raw_sql_query_3 = """
    SELECT distinct on (device_id)
    created_datetime + interval '1 hour' as ccreated_datetime,*
    FROM device_esps24
    order by device_id desc,created_datetime desc
    """
    

    try:
        list_sapa= Device_SAPA_Abstract.objects.raw(raw_sql_query_1)
        list_ospm = Device_OSPM_Abstract.objects.raw(raw_sql_query_2)
        list_esps = Device_OSPM_Abstract.objects.raw(raw_sql_query_3)
        # list_sata = Device_OSPM_Abstract.objects.raw(raw_sql_query_4)
        
        serialized_sapa= SAPAserializer_12(list_sapa,many=True)
        serialized_ospm= OSPMserializer_12(list_ospm,many=True)
        serialized_esps= OSPMserializer_12(list_esps,many=True)
        # serialized_sata= OSPMserializer_12(list_sata,many=True)
        
        return Response(
                {
                    "SAPA": serialized_sapa.data,
                    "OSPM": serialized_ospm.data,
                    "ESPS": serialized_esps.data,
                    # "SATA": serialized_sata.data,
                }
            )
        
    except Exception as e:
        return Response('there is problem')   
        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def sapa_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    granularity=int(request.GET.get("granularity"))
    raw_sql_query= " "
    serializer= SAPAserializer_excel_hourly
    template="template_sapa_hourly.xlsx"
    if device_id in [131,132,125]:
        template= "template_ospm_hourly.xlsx"
        
    if int(request.GET.get("granularity")) ==4:
        raw_sql_query = """
                        SELECT
                            time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                            device_id,
                            so2,
                            no2,
                            o3,
                            co,
                            pm10,
                            pm25
                        FROM
                            device_sapa24
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s 
                        ORDER BY ccreated_datetime DESC
                            
                        """
    
    elif int(request.GET.get("granularity")) ==3:
        raw_sql_query = """
                        SELECT
                    time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                    device_id,
                    so2,
                    no2,
                    o3,
                    co,
                    pm10,
                    pm25
                FROM
                    device_sapa12
                WHERE
                    created_datetime BETWEEN %s AND %s AND device_id = %s
                ORDER BY ccreated_datetime DESC
                            
                        """ 
    elif int(request.GET.get("granularity")) == 2:
            raw_sql_query = """
                            SELECT
                                time_bucket_gapfill('1 day', gas.day) + interval '1 day 11 hour' as ccreated_datetime,
                                gas.device_id,
                                gas.so2_max as so2,
                                gas.no2_max as no2,
                                gas.o3_max as o3,
                                gas.co_max as co,
                                particle.pm10_daily as pm10,
                                particle.pm25_daily as pm25
                            FROM
                                daily_average_gas_sapa gas
                            JOIN
                                daily_average_particle_sapa particle ON gas.device_id = particle.device_id AND gas.day = particle.day
                            WHERE
                                gas.day BETWEEN %s AND %s AND gas.device_id = %s
                            ORDER BY gas.day DESC
                            
                        """
       
    elif int(request.GET.get("granularity")) ==1:
            raw_sql_query = f"""
                SELECT
                    time_bucket_gapfill('1 hour', hour) + interval '1 hour' as ccreated_datetime,
                    device_id,
                    so2_avg as so2,
                    no2_avg as no2,
                    o3_avg as o3,
                    co_avg as co,
                    pm10_avg as pm10,
                    pm25_avg as pm25,
                    temperature_avg as temperature,
                    humidity_avg as humidity
                FROM
                    hourly_average_sapa
                WHERE
                    hour BETWEEN %s AND %s AND device_id = %s
                ORDER BY hour DESC
                
            """
            template="template_sapa.xlsx"
            if device_id in [131,132]:
                template= "template_ospm.xlsx"
         
    elif int(request.GET.get("granularity")) ==10:
            raw_sql_query = """
                        SELECT
                            created_datetime as ccreated_datetime,
                            device_id,
                            so2,
                            no2,
                            o3,
                            co,
                            pm10,
                            pm25,
                            temperature,
                            humidity
                        FROM
                            device_test
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s and device = 'SAPA'
                        ORDER BY created_datetime DESC
                            
                        """
            template="template_sapa.xlsx"
            if device_id in [131,132]:
                template= "template_ospm.xlsx"
                
    elif int(request.GET.get("granularity")) == 0:
        raw_sql_query = """
                
                select
                    time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                    device_id,
                    avg(so2) as so2,
                    avg(no2) as no2 ,
                    avg(o3) as o3,
                    avg(co) as co,
                    avg(pm10) as pm10,
                    avg(pm25) as pm25,
                    avg(temperature) as temperature,
                    avg(humidity) as humidity
                FROM
                    device_sapa
                WHERE
                    created_datetime BETWEEN %s AND %s AND device_id = %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            """
        template="template_sapa.xlsx"
        if device_id in [131,132]:
                template= "template_ospm.xlsx"
            
     
    result = Device_SAPA_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
    qs=[]
    for row in result:
                    processed_data = {

                            'created_datetime':datetime2jalali(row.ccreated_datetime),
                            'so2': round(row.so2,1) if row.so2 and 0 < row.so2 <=1100 else None,
                            'no2': round(row.no2,1) if row.no2 and 0 < row.no2 <=1100 else None,
                            'o3':  round(row.o3,1) if row.o3 and 0 < row.o3 <=1100 else None,
                            'co':  round(row.co,1) if row.co and 0 < row.co <=13000 else None,
                            'pm10': round(row.pm10,1) if row.pm10 and 0 < row.pm10 <=31000 else None,
                            'pm25': round(row.pm25,1) if row.pm25 and 0 < row.pm25 <=31000 else None,
                            'AQI':row.AQI(), 
                            'mainPollutant':row.mainPollutant()
                    }
                    if device_id in [131,132]:
                        processed_data = {
                            'created_datetime':datetime2jalali(row.ccreated_datetime),
                            'pm10': row.pm10,
                            'pm25': row.pm25,
                            'AQI':row.AQI(), 
                            'mainPollutant':row.mainPollutant()
                        }
                    if granularity == 1 or granularity == 0  or granularity == 10  :
                        processed_data['temperature'] = round(row.temperature,1) if row.temperature else row.temperature
                        processed_data['humidity'] = round(row.humidity,1) if row.humidity else row.humidity
                    qs.append(processed_data.values())

    with open(template, "rb") as template:
            stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

    response = StreamingHttpResponse(
                    stream,
                    content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
                )
    response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
    return response

@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def sata2_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    start_date_str = unquote(request.GET.get('start_date'))
    start_date_str=start_date_str.split(" GMT")[0]
    end_date_str = unquote(request.GET.get('end_date'))
    end_date_str=end_date_str.split(" GMT")[0]
    start_date=datetime.strptime(start_date_str,"%a %b %d %Y %H:%M:%S")
    end_date=datetime.strptime(end_date_str,"%a %b %d %Y %H:%M:%S")
    granularity=int(request.GET.get("granularity"))
    raw_sql_query= " "
    template="template_sata2.xlsx"
    raw_sql_query = """
                
                select
                    time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                    device_id,
                    avg(solar_radiation) as solar_radiation,
                    avg(rain) as rain ,
                    avg(snow) as snow,
                    avg(evaporation) as evaporation,
                    avg(wind_speed) as wind_speed,
                    avg(wind_direction) as wind_direction,
                    avg(soil_temperature) as soil_temperature,
                    avg(soil_moisture) as soil_moisture,
                    avg(temperature) as temperature,
                    avg(humidity) as humidity
                FROM
                    device_sata2
                WHERE
                    created_datetime BETWEEN %s AND %s AND device_id = %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            """

     
    result = Device_SATA2_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
    qs=[]
    for row in result:
                    processed_data = {

                            'created_datetime':datetime2jalali(row.ccreated_datetime),
                            'solar_radiation': round(row.solar_radiation,1) if row.solar_radiation is not None else None,
                            'rain': round(row.rain,1) if row.rain is not None else None,
                            'snow':  round(row.snow,1) if row.snow is not None else None,
                            'evaporation':  round(row.evaporation,1) if row.evaporation is not None else None,
                            'wind_speed': round(row.wind_speed,1) if row.wind_speed is not None else None,
                            'wind_direction': round(row.wind_direction,1) if row.wind_direction is not None else None,
                            'soil_temperature':round(row.soil_temperature,1) if row.soil_temperature is not None  else None,
                            'soil_moisture':round(row.soil_moisture,1) if row.soil_moisture is not None else None,
                            'temperature':round(row.temperature,1) if row.temperature is not None else None,
                            'humidity':round(row.humidity,1) if row.humidity is not None else None
                    }
                    qs.append(processed_data.values())

    with open(template, "rb") as template:
            stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

    response = StreamingHttpResponse(
                    stream,
                    content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
                )
    response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
    return response
  

@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def sata_excel(request):
    start_date_str = unquote(request.GET.get('start_date'))
    start_date_str=start_date_str.split(" GMT")[0]
    end_date_str = unquote(request.GET.get('end_date'))
    end_date_str=end_date_str.split(" GMT")[0]
    device_id = int(request.GET.get('device_id'))
    # start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    # end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    start_date=datetime.strptime(start_date_str,"%a %b %d %Y %H:%M:%S")
    end_date=datetime.strptime(end_date_str,"%a %b %d %Y %H:%M:%S")
    granularity=int(request.GET.get("granularity"))
    chunk_size = 10000
    raw_sql_query= " "
    template="template_sata_hourly.xlsx"
    
    if int(request.GET.get("granularity")) == 2:
            raw_sql_query = """
                            SELECT
                                time_bucket_gapfill('1 day', gas.day) + interval '1 day 11 hour' as ccreated_datetime,
                                gas.device_id,
                                gas.so2_max as so2,
                                gas.no2_max as no2,
                                gas.o3_max as o3, 
                                gas.co_max as co,
                                particle.pm10_daily as pm10,
                                particle.pm25_daily as pm25
                            FROM
                                daily_average_gas_sata gas
                            JOIN
                                daily_average_particle_sata particle ON gas.device_id = particle.device_id AND gas.day = particle.day
                            WHERE
                                gas.day BETWEEN %s AND %s AND gas.device_id = %s
                            ORDER BY gas.day DESC
                        """
                        
    elif int(request.GET.get("granularity")) ==1:
            raw_sql_query = """
                SELECT
                    time_bucket_gapfill('1 hour', hour) + interval '1 hour' as ccreated_datetime,
                    device_id,
                    so2_avg as so2,
                    no2_avg as no2,
                    o3_avg as o3,
                    co_avg as co,
                    pm10_avg as pm10, 
                    pm25_avg as pm25,
                    temperature_avg as temperature,
                    humidity_avg as humidity
                FROM
                    hourly_average_sata
                WHERE
                    hour BETWEEN %s AND %s AND device_id = %s
                ORDER BY hour DESC
            """
            template="template_sata.xlsx"
         
    elif int(request.GET.get("granularity")) ==0:
            raw_sql_query = """
                SELECT
                time_bucket_gapfill('3 minutes', created_datetime) AS ccreated_datetime,
                device_id,
                avg(so2) as so2,
                avg(no2) as no2,
                avg(o3) as o3,
                avg(co) as co,
                avg(pm10) as pm10,
                avg(pm25) as pm25,
                avg(temperature) as temperature,
                avg(humidity) as humidity,
                avg(pressure) as pressure,
                avg(tvoc) as tvoc,
                avg(winddirection) as winddirection,
                avg(windspeed) as windspeed,
                avg(spl) as spl
                FROM device_sata
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            """
            template="template_sata.xlsx"
            
    try:
        
        result = Device_SATA_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
        qs = []
          
        for row in result:
                    processed_data = {

                            'created_datetime':datetime2jalali(row.ccreated_datetime),
                            'so2': round(row.so2) if row.so2 else row.so2,
                            'no2': round(row.no2) if row.no2 else row.no2,
                            'o3': round(row.o3) if row.o3 else row.o3,
                            'co': round(row.co,1) if row.co else row.co,
                            'pm10': round(row.pm10,1) if row.pm10 else row.pm10,
                            'pm25': round(row.pm25,1) if row.pm25 else row.pm25,
                            'AQI':row.AQI(),
                            'mainPollutant': row.mainPollutant()
                    }
                    if granularity == 0 or granularity == 1 :
                        processed_data['temperature'] = round(row.temperature,1) if row.temperature else row.temperature
                        processed_data['humidity'] = round(row.humidity,1) if row.humidity else row.humidity
                        processed_data['pressure']= round(row.pressure,1) if row.pressure else row.pressure
                        processed_data['spl']= round(row.spl,1) if row.spl else row.spl
                        processed_data['tvoc']= round(row.tvoc) if row.tvoc else row.tvoc
                    qs.append(processed_data.values())

        with open(template, "rb") as template:
                    stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

        response = StreamingHttpResponse(
                    stream,
                    content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
                )
        response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
        return response
    except Exception as e:
        return Response('error')

@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def ospm_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    granularity=int(request.GET.get("granularity",1))
    chunk_size = 10000
    raw_sql_query= " "
    count_query = " "
    template="template_ospm_hourly.xlsx"
    
    
        
    if int(request.GET.get("granularity")) == 2:
            raw_sql_query = """
            SELECT
                time_bucket_gapfill('1 day', day) + interval '1 day 11 hour' as ccreated_datetime,
                device_id,
                pm10_daily as pm10,
                pm25_daily as pm25
            FROM
                daily_average_particle_ospm
            WHERE
                day BETWEEN %s AND %s AND device_id = %s
            order by day desc
            """
 
    elif int(request.GET.get("granularity")) ==1:
            raw_sql_query = f"""
            SELECT
                time_bucket_gapfill('1 hour', hour) + interval '1 hour' as ccreated_datetime,
                device_id,
                pm10_avg as pm10,
                pm25_avg as pm25,
                temperature_avg as temperature,
                humidity_avg as humidity
            FROM
                hourly_average_ospm
            WHERE
                hour BETWEEN %s AND %s AND device_id = %s
            order by hour desc
            """
            template="template_ospm.xlsx"
          
    elif int(request.GET.get("granularity")) ==10 :
        raw_sql_query = """
                        SELECT
                            created_datetime as ccreated_datetime,
                            device_id,
                            pm10,
                            pm25,
                            temperature,
                            humidity
                        FROM
                            device_test
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s and device = 'OSPM'
                        ORDER BY created_datetime DESC
                            
                        """
        template="template_ospm.xlsx"
    
    elif int(request.GET.get("granularity")) ==3:
        raw_sql_query = """
                        SELECT
                            time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                            device_id,
                            pm10,
                            pm25
                        FROM
                            device_ospm12
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s 
                        ORDER BY created_datetime DESC
                            
                        """
    
    elif int(request.GET.get("granularity")) ==4:
        raw_sql_query = """
                        SELECT
                            time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                            device_id,
                            pm10,
                            pm25
                        FROM
                            device_ospm24
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s 
                        ORDER BY created_datetime DESC
                            
                        """
    elif int(request.GET.get("granularity")) == 0:
        raw_sql_query = """
                
                select
                    time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                    device_id,
                    avg(pm10) as pm10,
                    avg(pm25) as pm25,
                    avg(temperature) as temperature,
                    avg(humidity) as humidity
                FROM
                    device_ospm
                WHERE
                    created_datetime BETWEEN %s AND %s AND device_id = %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            """
        template="template_ospm.xlsx"
            
    try:
      
            qs = []
            result = Device_OSPM_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
            for row in result:
                    processed_data = {

                            'created_datetime': datetime2jalali(row.ccreated_datetime),
                            'pm10': round(row.pm10,1) if row.pm10 else row.pm10,
                            'pm25': round(row.pm25,1) if row.pm25 else row.pm25,
                            'AQI': row.AQI(),
                            'mainPollutant': row.mainPollutant()
                    }
                    if granularity == 1 or granularity == 0 or granularity == 10 :
                        processed_data['temperature'] = round(row.temperature,1) if row.temperature else row.temperature
                        processed_data['humidity'] = round(row.humidity,1) if row.humidity else row.humidity
                    qs.append(processed_data.values())
                    

            with open(template, "rb") as template:
                stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

            response = StreamingHttpResponse(
                stream,
                content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
            return response
    except Exception as e:
        return Response('error')

@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def ospl_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    granularity=int(request.GET.get("granularity",0))
    chunk_size = 10000
    template="template_ospl.xlsx"
    serializer = OSPLserializer_new
    
    
    if int(request.GET.get("granularity")) ==0:
            raw_sql_query = """
                SELECT
                time_bucket_gapfill(
                    '5 minutes', created_datetime) AS ccreated_datetime,
                device_id,
                avg(spl) AS spl,
                avg(pressure_amb) AS pressure_amb,
                avg(temperature) AS temperature,
                avg(humidity) AS humidity
                FROM device_ospl
                where  created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            """
            # count_query= """SELECT COUNT(*) FROM
            #         device_ospl
            #     WHERE
            #         created_datetime BETWEEN %s AND %s AND device_id = %s
    
            # """
    elif int(request.GET.get("granularity")) ==1:
            raw_sql_query = '''
                SELECT
                        time_bucket_gapfill('1 hour', hour) AS ccreated_datetime,
                        device_id,
                        avg(leq) as spl,
                        CASE WHEN avg(pressure_amb_avg) between 0 and 120 THEN avg(pressure_amb_avg) ELSE NULL END as pressure_amb,
                        CASE WHEN avg(temperature_avg) between -45 and 95 THEN avg(temperature_avg) ELSE NULL END as temperature,
                        CASE WHEN avg(humidity_avg) between 0 and 100 THEN avg(humidity_avg) ELSE NULL END as humidity
                        FROM hourly_average_ospl
                        where hour BETWEEN %s and %s and device_id= %s
                        GROUP BY ccreated_datetime,device_id
                        ORDER BY ccreated_datetime DESC
                '''
            template="template_leq_hourly.xlsx"
    elif int(request.GET.get("granularity")) ==2:
            raw_sql_query = '''
            SELECT
                            time_bucket_gapfill('1 day', d.day) as ccreated_datettime,
                            d.device_id as device_id,
                            10 * log((15 * power(10.0, avg(d.leq )/ 10.0) +9 * power(10.0, (avg(n.leq) + 10) / 10.0)) / 24.0) AS leq,
                            LEAST(avg(d.leq_min),avg(n.leq_min)) as leq_min,
                            GREATEST(avg(d.leq_max),avg(n.leq_max)) as leq_max
                        FROM
                            daytime_leq d
                        JOIN
                            nighttime_leq n ON d.device_id = n.device_id AND time_bucket_gapfill('1 day', d.day) = time_bucket_gapfill('1 day', (n.day+ interval '2 hours')) 
                        WHERE
                            d.day >= %s AND d.day < %s AND d.device_id = %s
                        GROUP BY
                        ccreated_datettime,device_id
                        ORDER BY
						ccreated_datettime 
            '''
            serializer = LEQserializer_excel
            template="template_leq_daily.xlsx"
            
    elif int(request.GET.get("granularity")) ==23:
        raw_sql_query = '''
        SELECT
                time_bucket_gapfill('1 day', day) AS ccreated_datetime,
                device_id,
                avg(leq) as leq,
                avg(leq_min) as leq_min,
                avg(leq_max) as leq_max
                FROM nighttime_leq
                where day BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        template="template_leq.xlsx"
        serializer = LEQserializer_excel
        
    elif int(request.GET.get("granularity")) ==7:
        raw_sql_query = '''
        SELECT
                time_bucket_gapfill('1 day', day) AS ccreated_datetime,
                device_id,
                avg(leq) as leq,
                avg(leq_min) as leq_min,
                avg(leq_max) as leq_max
                FROM daytime_leq
                where day BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        template="template_leq.xlsx"
        serializer = LEQserializer_excel
        
    elif int(request.GET.get("granularity")) ==10:
        raw_sql_query = """
                        SELECT
                            created_datetime as ccreated_datetime,
                            device_id,
                            pm10 as spl,
                            no2 as pressure_amb,
			                temperature,
                            humidity
                        FROM
                            device_test
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s and device = 'OSPL'
                        ORDER BY created_datetime DESC
                            
                        """
        # count_query= """SELECT COUNT(*) FROM
        #             device_test
        #         WHERE
        #             created_datetime BETWEEN %s AND %s AND device_id = %s and device = 'OSPL'
    
        #     """
          
            
    try:                    
        with connections['default'].cursor() as cursor:
                cursor.execute(raw_sql_query,[start_date, end_date,device_id])
                rows = cursor.fetchall()
                columns = [col[0] for col in cursor.description]
                
                # Convert rows (tuples) to dictionaries using the column names
                results = [dict(zip(columns, row)) for row in rows]
                
                serialized_aqms= serializer(results,many=True)
        qs=[]
    
        # result = Device_SAPA_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
        for item in serialized_aqms.data:
            flattened_row = dict(item)
            if 'ccreated_datetime' in flattened_row and flattened_row['ccreated_datetime']:
                gregorian_datetime_str = flattened_row['ccreated_datetime']
                # try:
                #     gregorian_datetime = datetime.strptime(gregorian_datetime_str, '%Y-%m-%dT%H:%M:%S.%f')
                # except ValueError:
                #     gregorian_datetime = datetime.strptime(gregorian_datetime_str, '%Y-%m-%dT%H:%M:%S')
                gregorian_datetime_str = gregorian_datetime_str.split('.')[0]  # truncate microseconds if needed
                gregorian_datetime = datetime.strptime(gregorian_datetime_str, '%Y-%m-%dT%H:%M:%S')
                jalali_datetime = jdatetime.datetime.fromgregorian(datetime=gregorian_datetime).strftime('%Y-%m-%d %H:%M:%S')
                flattened_row['ccreated_datetime'] = jalali_datetime# Convert OrderedDict to a plain dictionary
                
            if 'device_id' in flattened_row:
                del flattened_row['device_id']
                
            qs.append(flattened_row.values())
                    

        with open(template, "rb") as template:
            stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

            response = StreamingHttpResponse(
                stream,
                content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
            return response
    except Exception as e:
        return Response(str(e))

@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def kit_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    device_type = int(request.GET.get('device_type'))
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    granularity=int(request.GET.get("granularity",0))
    template="template_kit.xlsx"
    serializer = KITserializer
    if int(request.GET.get("granularity")) ==0:
        raw_sql_query = '''
            SELECT
                    time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                    device_id,
                    device,
                    avg(pressure) as pressure,
                    avg(spl) as spl,
                    avg(voc) as voc
                    FROM device_kit
                    where created_datetime BETWEEN %s and %s and device_id= %s and device = %s
                    GROUP BY ccreated_datetime,device_id,device
                    ORDER BY ccreated_datetime DESC
        '''
    elif int(request.GET.get("granularity")) ==1:
        
        raw_sql_query = '''
            SELECT
                    time_bucket_gapfill('1 hour', hour) as ccreated_datetime,
                    device_id,
                    device,
                    avg(pressure_avg) as pressure,
                    avg(spl_avg) as spl,
                    avg(voc_avg) as voc
                    FROM hourly_average_kit
                    where hour BETWEEN %s and %s and device_id= %s and device = %s
                    GROUP BY ccreated_datetime,device_id,device
                    ORDER BY ccreated_datetime DESC
        '''
    elif int(request.GET.get("granularity")) ==10:
        raw_sql_query = """
                        SELECT
                            created_datetime as ccreated_datetime,
                            no2 as pressure,
                            pm10 as spl,
			                pm25 as voc
                        FROM
                            device_test
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s and device = 'KITHAVA' and so2 = %s
                        ORDER BY created_datetime DESC
                            
                        """
        serializer = KITserializer_test
    try:                    
        with connections['default'].cursor() as cursor:
                cursor.execute(raw_sql_query,[start_date, end_date,device_id,device_type])
                rows = cursor.fetchall()
                columns = [col[0] for col in cursor.description]
                
                # Convert rows (tuples) to dictionaries using the column names
                results = [dict(zip(columns, row)) for row in rows]
                
                serialized_aqms= serializer(results,many=True)
        qs=[]
    
        # result = Device_SAPA_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
        for item in serialized_aqms.data:
            flattened_row = dict(item)
            if 'ccreated_datetime' in flattened_row and flattened_row['ccreated_datetime']:
                gregorian_datetime_str = flattened_row['ccreated_datetime']
                # gregorian_datetime = datetime.strptime(gregorian_datetime_str, '%Y-%m-%dT%H:%M:%S')
                gregorian_datetime = datetime.fromisoformat(gregorian_datetime_str)
                jalali_datetime = jdatetime.datetime.fromgregorian(datetime=gregorian_datetime).strftime('%Y-%m-%d %H:%M:%S')
                flattened_row['ccreated_datetime'] = jalali_datetime# Convert OrderedDict to a plain dictionary
                
            if 'device_id' in flattened_row:
                del flattened_row['device_id']
            if 'device' in flattened_row:
                del flattened_row['device']
                
            qs.append(flattened_row.values())
                    

        with open(template, "rb") as template:
            stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

            response = StreamingHttpResponse(
                stream,
                content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
            return response
    except Exception as e:
        return Response('error')
        # return Response(str(e))
        
        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def opsga_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    granularity=int(request.GET.get("granularity"))
    raw_sql_query= " "
    template="template_sapa3.xlsx"
    
    
    if int(request.GET.get("granularity")) ==0:
            raw_sql_query = '''
                SELECT
                time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                device_id,
                avg(so2) as so2,
                avg(no2) as no2,
                avg(o2) as o2,
                avg(co) as co,
                avg(no) as no,
                avg(flow) as flow
                FROM device_opsga
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            '''
            template="template_sapa3.xlsx"
    elif int(request.GET.get("granularity")) ==1:
            raw_sql_query = '''
                SELECT
                time_bucket_gapfill('1 hour', hour) as ccreated_datetime,
                device_id,
                avg(so2_avg) as so2,
                avg(no2_avg) as no2,
                avg(o2_avg) as o2,
                avg(co_avg) as co,
                avg(no_avg) as no,
                avg(flow_avg) as flow
                FROM hourly_average_opsga
                where hour BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            '''
    elif int(request.GET.get("granularity")) == 10 :
        raw_sql_query = """
                        SELECT
                            created_datetime as ccreated_datetime,
                            device_id,
                            so2,
                            pm10 as no,
                            no2,
                            o3 as o2,
                            co,
                            pm25 as flow
                        FROM
                            device_test
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s and device ='OPSGA'
                        ORDER BY created_datetime DESC
                            
                        """
            

    result = Device_OPSGA_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
    qs=[]
    for row in result:
                    processed_data = {

                            'created_datetime':datetime2jalali(row.ccreated_datetime),
                            'so2': round(row.so2) if row.so2 != None else row.so2,
                            'no2': round(row.no2,1) if row.no2 != None else row.no2,
                            'o2':  round(row.o2,2) if row.o2 != None else row.so2,
                            'co':  round(row.co) if row.co != None else row.co,
                            'no': round(row.no) if row.no != None else row.no,
                            'flow': round(row.flow) if row.flow != None else row.flow,

                    }
                    if device_id == 104:
                        processed_data.pop('flow')
                    qs.append(processed_data.values())
    if device_id == 104:
        template ='template_opsga104.xlsx' 
    with open(template, "rb") as template:
            stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

    response = StreamingHttpResponse(
                    stream,
                    content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
                )
    response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
    return response

@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated,GranularityPermission])
def esps_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    granularity=int(request.GET.get("granularity",1))
    chunk_size = 10000
    raw_sql_query= " "
    count_query = " "
    template="template_ospm_hourly.xlsx"
    
    
        
    if int(request.GET.get("granularity")) == 2:
            raw_sql_query = """
            SELECT
                time_bucket_gapfill('1 day', day) + interval '1 day 11 hour' as ccreated_datetime,
                device_id,
                pm10_daily as pm10,
                pm25_daily as pm25
            FROM
                daily_average_particle_esps
            WHERE
                day BETWEEN %s AND %s AND device_id = %s
            order by day desc
            """
        
       
    elif int(request.GET.get("granularity")) ==1:
            raw_sql_query = """
            SELECT
            time_bucket_gapfill('1 hour', hour) + interval '1 hour' as ccreated_datetime,
            device_id,
            pm10_avg as pm10,
            pm25_avg as pm25,
            temperature_avg as temperature,
            humidity_avg as humidity
            FROM
                hourly_average_esps
            WHERE
                hour BETWEEN %s AND %s AND device_id = %s
            order by hour desc
            """
            template="template_ospm.xlsx"
  
    
    elif int(request.GET.get("granularity")) ==10:
        raw_sql_query = """
                        SELECT
                            created_datetime as ccreated_datetime,
                            device_id,
                            pm10,
                            pm25,
			                temperature,
                            humidity
                        FROM
                            device_test
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s and device ='ESPS'
                        ORDER BY created_datetime DESC
                            
                        """
        template="template_ospm.xlsx"
        
    elif int(request.GET.get("granularity")) ==3:
        raw_sql_query = """
                        SELECT
                            time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                            device_id,
                            pm10,
                            pm25
                        FROM
                            device_esps12
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s 
                        ORDER BY created_datetime DESC
                            
                        """
    
    elif int(request.GET.get("granularity")) ==4:
        raw_sql_query = """
                        SELECT
                            time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                            device_id,
                            pm10,
                            pm25
                        FROM
                            device_esps24
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s 
                        ORDER BY created_datetime DESC
                            
                        """
    elif int(request.GET.get("granularity")) == 0:
        raw_sql_query = """
                
                select
                    time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                    device_id,
                    avg(pm10) as pm10,
                    avg(pm25) as pm25,
                    avg(temperature) as temperature,
                    avg(humidity) as humidity
                FROM
                    device_esps
                WHERE
                    created_datetime BETWEEN %s AND %s AND device_id = %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
            """
        template="template_ospm.xlsx"
    try:
       
            result = Device_ESPS_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
            qs = []
         
            for row in result:
                    processed_data = {

                            'created_datetime': datetime2jalali(row.ccreated_datetime),
                            'pm10': round(row.pm10,1) if row.pm10 else row.pm10,
                            'pm25': round(row.pm25,1) if row.pm25 else row.pm25,
                            'AQI':row.AQI(),
                            'mainPollutant': row.mainPollutant()
                    }
                    if  granularity == 1 or granularity == 0 or granularity == 10  :
                        if device_id !=126 :
                            processed_data['temperature'] = round(row.temperature,1) if row.temperature else row.temperature
                            processed_data['humidity'] = round(row.humidity,1) if row.humidity else row.humidity
                    qs.append(processed_data.values())

            with open(template, "rb") as template:
                stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template, batch_size=50)

            response = StreamingHttpResponse(
                stream,
                content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
            return response
    except Exception as e:
        return Response(str(e))
        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataAir_hourly(request):
    raw_sql_query_1 = """
        SELECT DISTINCT ON (device_id)
            hour + interval '1 hour' as ccreated_datetime,
            device_id,
            so2_avg as so2,
            no2_avg as no2,
            o3_avg as o3,
            co_avg as co,
            pm10_avg as pm10,
            pm25_avg as pm25,
            temperature_avg as temperature,
            humidity_avg as humidity
        FROM
            hourly_average_sapa
        ORDER BY device_id, hour DESC
    """
    raw_sql_query_2 = """
        SELECT DISTINCT ON (device_id)
            hour + interval '1 hour' as ccreated_datetime,
            device_id,
            pm10_avg as pm10,
            pm25_avg as pm25,
            temperature_avg as temperature,
            humidity_avg as humidity
        FROM
            hourly_average_ospm
        ORDER BY device_id, hour DESC
    """
    raw_sql_query_3= """
        SELECT DISTINCT ON (device_id)
            hour + interval '1 hour' as ccreated_datetime,
            device_id,
            pm10_avg as pm10,
            pm25_avg as pm25,
            temperature_avg as temperature,
            humidity_avg as humidity
        FROM
            hourly_average_esps
        ORDER BY device_id, hour DESC
    """
    raw_sql_query_4 = f"""
        SELECT DISTINCT ON (device_id)
            hour + interval '1 hour' as ccreated_datetime,
            device_id,
            so2_avg as so2,
            no2_avg as no2,
            o3_avg as o3,
            co_avg as co,
            pm10_avg as pm10,
            pm25_avg as pm25,
            pressure_avg as pressure,
            spl_avg as spl,
            tvoc_avg as tvoc,
            temperature_avg as temperature,
            humidity_avg as humidity
            
        FROM
            hourly_average_sata
        ORDER BY device_id, hour DESC
    """

   
    try:
        
        list_sapa=Device_SAPA_Abstract.objects.raw(raw_sql_query_1)
        list_ospm=Device_OSPM_Abstract.objects.raw(raw_sql_query_2)
        list_esps=Device_ESPS_Abstract.objects.raw(raw_sql_query_3)
        list_sata=Device_SATA_Abstract.objects.raw(raw_sql_query_4)
                  
        serialized_sapa= SAPAserializer_new(list_sapa,many=True,context={"granularity": 1})
        serialized_ospm= OSPMserializer_new(list_ospm,many=True,context={"granularity": 1})
        serialized_esps= ESPSserializer_new(list_esps,many=True,context={"granularity": 1})
        serialized_sata= SATAserializer_new(list_sata,many=True,context={"granularity": 1})

            
        return Response(
                {
                    "SAPA": serialized_sapa.data,
                    "OSPM": serialized_ospm.data,
                    "ESPS": serialized_esps.data,
                    "SATA": serialized_sata.data,
                }
        )
    except OperationalError as e:
        return Response('there is problem')
       
       
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataAir_daily(request):
    raw_sql_query_1 = f"""
        SELECT DISTINCT ON (gas.device_id)
            gas.day + interval '1 day 1 hour' as ccreated_datetime,
            gas.device_id,
            gas.so2_max as so2,
            gas.no2_max as no2,
            gas.o3_max as o3,
            gas.co_max as co,
            particle.pm10_daily as pm10,
            particle.pm25_daily as pm25
            -- Add AQI calculations if needed
        FROM
            daily_average_gas_sapa gas
        JOIN
            daily_average_particle_sapa particle ON gas.device_id = particle.device_id AND gas.day = particle.day
        order by gas.device_id, gas.day desc
    """
    raw_sql_query_2 = f"""
        SELECT DISTINCT ON (device_id)
            day + interval '1 day 1 hour' as ccreated_datetime,
            device_id ,
            pm10_daily as pm10,
            pm25_daily as pm25
        FROM
            daily_average_particle_ospm
        ORDER BY device_id, day DESC
    """
    raw_sql_query_3= f"""
        SELECT DISTINCT ON (device_id)
            day + interval '1 day 1 hour' as ccreated_datetime ,
            device_id,
            pm10_daily as pm10,
            pm25_daily as pm25
        FROM
            daily_average_particle_esps
        ORDER BY device_id, day DESC
    """
    raw_sql_query_4 = f"""
        SELECT DISTINCT ON (gas.device_id)
            gas.day + interval '1 day 1 hour' as ccreated_datetime,
            gas.device_id,
            gas.so2_max as so2,
            gas.no2_max as no2,
            gas.o3_max as o3,
            gas.co_max as co,
            particle.pm10_daily as pm10,
            particle.pm25_daily as pm25
       
        FROM
            daily_average_gas_sata gas
        JOIN
            daily_average_particle_sata particle ON gas.device_id = particle.device_id AND gas.day = particle.day
        order by gas.device_id, gas.day desc
    """
    try:
        
        list_sapa=Device_SAPA_Abstract.objects.raw(raw_sql_query_1)
        list_ospm=Device_OSPM_Abstract.objects.raw(raw_sql_query_2)
        list_esps=Device_ESPS_Abstract.objects.raw(raw_sql_query_3)
        list_sata=Device_SATA_Abstract.objects.raw(raw_sql_query_4)
                  
        serialized_sapa= SAPAserializer_new(list_sapa,many=True)
        serialized_ospm= OSPMserializer_new(list_ospm,many=True)
        serialized_esps= ESPSserializer_new(list_esps,many=True)
        serialized_sata= SATAserializer_new(list_sata,many=True)

            
        return Response(
                {
                    "SAPA": serialized_sapa.data,
                    "OSPM": serialized_ospm.data,
                    "ESPS": serialized_esps.data,
                    "SATA": serialized_sata.data,
                }
        )
    except OperationalError as e:
        return Response('there is problem')

    

@api_view(["GET","POST"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataStack(request):
    # opeda_101= OPEDA_102.objects.last()

    # list_opeda =[opeda_101]
    # list_show_opeda=[]
    # for item in list_opeda:
    #       if item:
    #           list_show_opeda.append(item)
    
    list_opsga =[]          
    raw_sql_query_1 = f"""
        select time_bucket('30 minutes', created_datetime) AS ccreated_datetime,device_id,so2, no2,no,co,flow,o2,h2s,dust,amb,temperature from device_opsga where device_id = %s order by created_datetime desc limit 1
    """  
    try:
            for i in  DeviceInfo.objects.filter(device="OPSGA").values_list("device_id",flat=True):
                try:
                    a=Device_OPSGA_Abstract.objects.raw(raw_sql_query_1,[i])[0]
                    list_opsga.append(a)
         
                    
                except Exception as e:
                     continue
    # opsga_101= OPSGA_101.objects.last()

    # list_opsga =[opsga_101]
    # list_show_opsga=[]
    # for item in list_opsga:
    #       if item:
    #           list_show_opsga.append(item)
            # serializer_opeda = OPEDAserializer(list_show_opeda,many=True)
            serializer_opsga= OPSGAserializer_new(list_opsga,many=True)
            return Response(
                {
                    
                    # "OPEDA": serializer_opeda.data,
                    "OPSGA": serializer_opsga.data,
                }
            )
    except OperationalError as e:
        return Response('there is problem')
    
         
class DevicesListView(ListAPIView):
    
    permission_classes = (IsAuthenticated,GranularityPermission)
    authentication_classes=(TokenAuthentication,JWTAuthentication,)
   

    def get_queryset(self):
        start_date_str = self.request.GET.get('start_date', (datetime.now() - timedelta(days=60)).strftime('%Y-%m-%d %H:%M:%S'))
        end_date_str = self.request.GET.get('end_date', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
       
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
        device = self.kwargs["device"]
        id=self.kwargs["idStation"] 
        model_name = f'{device}_{id}'
        Model = apps.get_model('payesh', model_name)
        # model = device + "_"+ id
        return Model.objects.filter(
                    created_datetime__range=[start_date, end_date]
                ).order_by("-created_datetime")


    def get_serializer_class(self):
      serializer_obj = {
        'OPEDA': OPEDAserializer, 
        # 'OPSGA': OPSGAserializer, 
        'BNZN':TestBNZNserializer,
        # 'KitHava':KitHAVAserializer,
      }
      device = self.kwargs["device"]
      return serializer_obj[device]
      
class DevicesListView_new(ListAPIView):
    permission_classes = (IsAuthenticated,GranularityPermission)
    authentication_classes=(TokenAuthentication,JWTAuthentication,)
    def get_queryset(self):
        
        start_date_str = self.request.GET.get('start_date', (datetime.now() - timedelta(days=60)).strftime('%Y-%m-%d %H:%M:%S'))
        end_date_str = self.request.GET.get('end_date', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
        
        device = self.kwargs["device"]
        id=int(self.kwargs["device_id"])
        granularity = self.kwargs["granularity"]
        
        
        sapa_query_0 = '''
        SELECT
                time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                device_id,
                avg(so2) as so2,
                avg(no2) as no2,
                avg(o3) as o3,
                avg(co) as co,
                avg(pm10) as pm10,
                avg(pm25) as pm25,
                avg(temperature) as temperature,
                avg(humidity) as humidity
                FROM device_sapa
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        sata2_query_0 = '''
        SELECT
                time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                device_id,
                avg(solar_radiation) as solar_radiation,
                avg(temperature) as temperature,
                avg(humidity) as humidity,
                avg(rain) as rain,
                avg(snow) as snow,
                avg(evaporation) as evaporation,
                avg(wind_speed) as wind_speed,
                avg(wind_direction) as wind_direction,
                avg(soil_temperature) as soil_temperature,
                avg(soil_moisture) as soil_moisture
                FROM device_sata2
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
       
        sapa_query_1 = """
        SELECT
            created_datetime + interval '1 hour' as ccreated_datetime,
            device_id,
            CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
            CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
            CASE WHEN so2 between 0 and 1100 THEN so2 ELSE NULL END as so2,
            CASE WHEN no2 between 0 and 1100 THEN no2 ELSE NULL END as no2,
            CASE WHEN co between 0 and 13000 THEN co ELSE NULL END as co,
            CASE WHEN o3 between 0 and 1100 THEN o3 ELSE NULL END as o3,
            CASE WHEN temperature between -45 and 95 THEN temperature ELSE NULL END as temperature,
            CASE WHEN humidity between 0 and 100 THEN humidity ELSE NULL END as humidity
        FROM (
        SELECT
                    time_bucket_gapfill('1 hour', hour) as created_datetime,
                    device_id,
                    avg(so2_avg) as so2,
                    avg(no2_avg) as no2,
                    avg(o3_avg) as o3,
                    avg(co_avg) as co,
                    avg(pm10_avg) as pm10,
                    avg(pm25_avg) as pm25,
                    avg(temperature_avg) as temperature,
                    avg(humidity_avg) as humidity
                FROM
                    hourly_average_sapa
                WHERE
                    hour BETWEEN %s AND %s AND device_id = %s
                GROUP BY
                created_datetime, device_id
        ) subquery
        ORDER BY
            ccreated_datetime DESC;
        """
        sapa_query_2 = """
                    SELECT
                        created_datetime + interval '1 day 11 hour' as ccreated_datetime,
                        device_id,
                        CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                        CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
                        CASE WHEN so2 between 0 and 1100 THEN so2 ELSE NULL END as so2,
                        CASE WHEN no2 between 0 and 1100 THEN no2 ELSE NULL END as no2,
                        CASE WHEN co between 0 and 13000 THEN co ELSE NULL END as co,
                        CASE WHEN o3 between 0 and 1100 THEN o3 ELSE NULL END as o3
                    FROM (
                    SELECT
                        time_bucket_gapfill('1 day', gas.day) as created_datetime,
                        gas.device_id as device_id, 
                        avg(gas.so2_max) as so2,
                        avg(gas.no2_max) as no2,
                        avg(gas.o3_max) as o3,
                        avg(gas.co_max) as co,
                        avg(particle.pm10_daily) as pm10,
                        avg(particle.pm25_daily) as pm25
                    FROM
                        daily_average_gas_sapa gas
                    JOIN
                        daily_average_particle_sapa particle ON gas.device_id = particle.device_id AND time_bucket_gapfill('1 day', gas.day) = time_bucket_gapfill('1 day', particle.day)
                    WHERE
                        gas.day BETWEEN %s AND %s AND gas.device_id = %s
                    GROUP BY
					time_bucket_gapfill('1 day', gas.day),gas.device_id
                    ) subquery
                    ORDER BY
                        ccreated_datetime DESC;
    
        """
        sapa_query_12='''
        SELECT
                time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                device_id,
                CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
                CASE WHEN so2 between 0 and 1100 THEN so2 ELSE NULL END as so2,
                CASE WHEN no2 between 0 and 1100 THEN no2 ELSE NULL END as no2,
                CASE WHEN co between 0 and 13000 THEN co ELSE NULL END as co,
                CASE WHEN o3 between 0 and 1100 THEN o3 ELSE NULL END as o3
                FROM device_sapa12
                where created_datetime BETWEEN %s and %s and device_id= %s
                ORDER BY ccreated_datetime DESC
        '''
        sapa_query_24='''
        SELECT
                time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                device_id,
                CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
                CASE WHEN so2 between 0 and 1100 THEN so2 ELSE NULL END as so2,
                CASE WHEN no2 between 0 and 1100 THEN no2 ELSE NULL END as no2,
                CASE WHEN co between 0 and 13000 THEN co ELSE NULL END as co,
                CASE WHEN o3 between 0 and 1100 THEN o3 ELSE NULL END as o3
           
                FROM device_sapa24
                where created_datetime BETWEEN %s and %s and device_id= %s
                ORDER BY ccreated_datetime DESC
        '''
        
        ospm_query_0 = '''
        SELECT
                time_bucket_gapfill('3 minutes', created_datetime) AS ccreated_datetime,
                device_id,
                avg(pm10) as pm10,
                avg(pm25) as pm25,
                avg(temperature) as temperature,
                avg(humidity) as humidity
                FROM device_ospm
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        ospm_query_1 = """
        SELECT
            created_datetime + interval '1 hour' as ccreated_datetime,
            device_id,
            CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
            CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
            CASE WHEN temperature between -45 and 95 THEN temperature ELSE NULL END as temperature,
            CASE WHEN humidity between 0 and 100 THEN humidity ELSE NULL END as humidity
        FROM (
        SELECT
            time_bucket_gapfill('1 hour', hour)  as created_datetime,
            device_id,
            avg(pm10_avg) as pm10,
            avg(pm25_avg) as pm25,
            avg(temperature_avg) as temperature,
            avg(humidity_avg) as humidity
        FROM
            hourly_average_ospm
        WHERE
            hour BETWEEN %s AND %s AND device_id = %s
        GROUP BY
        created_datetime, device_id
        ) subquery
        ORDER BY
            ccreated_datetime DESC;
        
        """
        ospm_query_2 = """
        SELECT
            created_datetime + interval '1 day 11 hour' as ccreated_datetime,
            device_id,
            CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
            CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25
        FROM (
        SELECT
            time_bucket_gapfill('1 day', day) as created_datetime,
            device_id,
            avg(pm10_daily) as pm10,
            avg(pm25_daily) as pm25
        FROM
            daily_average_particle_ospm
        WHERE
            day BETWEEN %s AND %s AND device_id = %s
        GROUP BY
        created_datetime, device_id
        ) subquery
        ORDER BY
            ccreated_datetime DESC;
        
        """
        ospm_query_12='''
        SELECT
                time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                device_id,
                CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25
                FROM device_ospm12
                where created_datetime BETWEEN %s and %s and device_id= %s
                ORDER BY ccreated_datetime DESC
        '''
        ospm_query_24='''
        SELECT
                time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                device_id,
                CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25
           
                FROM device_ospm24
                where created_datetime BETWEEN %s and %s and device_id= %s
                ORDER BY ccreated_datetime DESC
        '''
        esps_query_0 = '''
        SELECT
                time_bucket_gapfill('3 minutes', created_datetime) AS ccreated_datetime,
                device_id,
                avg(pm10) as pm10,
                avg(pm25) as pm25,
                avg(temperature) as temperature,
                avg(humidity) as humidity
                FROM device_esps
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        esps_query_1= """
        SELECT
                        created_datetime + interval '1 hour' as ccreated_datetime,
                        device_id,
                        CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                        CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
                        CASE WHEN temperature between -45 and 95 THEN temperature ELSE NULL END as temperature,
                        CASE WHEN humidity between 0 and 100 THEN humidity ELSE NULL END as humidity
        FROM (
        SELECT
            time_bucket_gapfill('1 hour', hour) as created_datetime,
            device_id,
            avg(pm10_avg) as pm10,
            avg(pm25_avg) as pm25,
            avg(temperature_avg) as temperature,
            avg(humidity_avg) as humidity
        FROM
            hourly_average_esps
        WHERE
            hour BETWEEN %s AND %s AND device_id = %s
        GROUP BY
                created_datetime, device_id
        ) subquery
        ORDER BY
            ccreated_datetime DESC;
        
        """
        esps_query_2= """
        SELECT
            created_datetime + interval '1 day 11 hour' as ccreated_datetime,
            device_id,
            CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
            CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25
           
        FROM (
            SELECT
                time_bucket_gapfill('1 day', day) as created_datetime,
                device_id,
                avg(pm10_daily) as pm10,
                avg(pm25_daily) as pm25
            FROM
                daily_average_particle_esps
            WHERE
                day BETWEEN %s AND %s
                AND device_id = %s
            GROUP BY
                created_datetime, device_id
        ) subquery
        ORDER BY
            ccreated_datetime DESC;
        """
        esps_query_12='''
        SELECT
                time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                device_id,
                CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25
          
                FROM device_esps12
                where created_datetime BETWEEN %s and %s and device_id= %s
                ORDER BY ccreated_datetime DESC
        '''
        esps_query_24='''
        SELECT
                time_bucket_gapfill('1 hour', created_datetime) + interval '1 hour' as ccreated_datetime,
                device_id,
                CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25
           
                FROM device_esps24
                where created_datetime BETWEEN %s and %s and device_id= %s
                ORDER BY ccreated_datetime DESC
        '''
        sata_query_0 = '''
        SELECT
                time_bucket_gapfill('3 minutes', created_datetime) AS ccreated_datetime,
                device_id,
                avg(so2) as so2,
                avg(no2) as no2,
                avg(o3) as o3,
                avg(co) as co,
                avg(pm10) as pm10,
                avg(pm25) as pm25,
                avg(temperature) as temperature,
                avg(humidity) as humidity,
                avg(pressure) as pressure,
                avg(tvoc) as tvoc,
                avg(winddirection) as winddirection,
                avg(windspeed) as windspeed,
                avg(spl) as spl
                FROM device_sata
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        sata_query_1= """
        SELECT
            created_datetime + interval '1 hour' as ccreated_datetime,
            device_id,
            CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
            CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
            CASE WHEN so2 between 0 and 1100 THEN so2 ELSE NULL END as so2,
            CASE WHEN no2 between 0 and 1100 THEN no2 ELSE NULL END as no2,
            CASE WHEN co between 0 and 13000 THEN co ELSE NULL END as co,
            CASE WHEN o3 between 0 and 1100 THEN o3 ELSE NULL END as o3,
            CASE WHEN temperature between -45 and 95 THEN temperature ELSE NULL END as temperature,
            CASE WHEN humidity between 0 and 100 THEN humidity ELSE NULL END as humidity,
            CASE WHEN pressure between 0 and 120 THEN pressure ELSE NULL END as pressure,
            CASE WHEN tvoc between 0 and 21000 THEN tvoc ELSE NULL END as tvoc,
            CASE WHEN winddirection between 0 and 360 THEN winddirection ELSE NULL END as winddirection,
            CASE WHEN windspeed between 0 and 114 THEN windspeed ELSE NULL END as windspeed,
            CASE WHEN spl between 30 and 140 THEN spl ELSE NULL END as spl
            
            
        FROM (
        SELECT
            time_bucket_gapfill('1 hour', hour) as created_datetime,
            device_id,
            avg(so2_avg) as so2,
            avg(no2_avg) as no2,
            avg(o3_avg) as o3,
            avg(co_avg) as co,
            avg(pm10_avg) as pm10,
            avg(pm25_avg) as pm25,
            avg(temperature_avg) as temperature,
            avg(humidity_avg) as humidity,
            avg(pressure_avg) as pressure,
            avg(tvoc_avg) as tvoc,
            avg(winddirection_avg) as winddirection,
            avg(windspeed_avg) as windspeed,
            avg(spl_avg) as spl
        FROM
            hourly_average_sata
        WHERE
            hour BETWEEN %s AND %s AND device_id = %s
        GROUP BY
            created_datetime, device_id
        ) subquery
        ORDER BY
            ccreated_datetime DESC;
        
        """
        sata_query_2 = """
                    SELECT
                        created_datetime + interval '1 day 11 hour' as ccreated_datetime,
                        device_id,
                        CASE WHEN pm10 between 0 and 31000 THEN pm10 ELSE NULL END as pm10,
                        CASE WHEN pm25 between 0 and 31000 THEN pm25 ELSE NULL END as pm25,
                        CASE WHEN so2 between 0 and 1100 THEN so2 ELSE NULL END as so2,
                        CASE WHEN no2 between 0 and 1100 THEN no2 ELSE NULL END as no2,
                        CASE WHEN co between 0 and 13000 THEN co ELSE NULL END as co,
                        CASE WHEN o3 between 0 and 1100 THEN o3 ELSE NULL END as o3
                    FROM (
                    SELECT
                        time_bucket_gapfill('1 day', gas.day) as created_datetime,
                        gas.device_id as device_id, 
                        avg(gas.so2_max) as so2,
                        avg(gas.no2_max) as no2,
                        avg(gas.o3_max) as o3,
                        avg(gas.co_max) as co,
                        avg(particle.pm10_daily) as pm10,
                        avg(particle.pm25_daily) as pm25
                    FROM
                        daily_average_gas_sata gas
                    JOIN
                        daily_average_particle_sata particle ON gas.device_id = particle.device_id AND time_bucket_gapfill('1 day', gas.day) = time_bucket_gapfill('1 day', particle.day)
                    WHERE
                        gas.day BETWEEN %s AND %s AND gas.device_id = %s
                    GROUP BY
					time_bucket_gapfill('1 day', gas.day),gas.device_id
                    ) subquery
                    ORDER BY
                        ccreated_datetime DESC;
            """
        ospl_query_0 = '''
        SELECT
                time_bucket_gapfill('5 minutes', created_datetime) AS ccreated_datetime,
                device_id,
                CASE WHEN avg(leq) between 25 and 145 THEN avg(leq) ELSE NULL END as spl,
                CASE WHEN avg(pressure) between 0 and 120 THEN avg(pressure) ELSE NULL END as pressure_amb,
                CASE WHEN avg(temperature) between -45 and 95 THEN avg(temperature) ELSE NULL END as temperature,
                CASE WHEN avg(humidity) between 0 and 100 THEN avg(humidity) ELSE NULL END as humidity
                FROM device_ospl
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        leq_query_1 = '''
        SELECT
                time_bucket_gapfill('1 hour', hour) AS ccreated_datetime,
                device_id,
                avg(leq) as leq,
                CASE WHEN avg(pressure_amb_avg) between 0 and 120 THEN avg(pressure_amb_avg) ELSE NULL END as pressure_amb_avg,
                CASE WHEN avg(temperature_avg) between -45 and 95 THEN avg(temperature_avg) ELSE NULL END as temperature_min,
                CASE WHEN avg(humidity_avg) between 0 and 100 THEN avg(humidity_avg) ELSE NULL END as humidity_avg
                FROM hourly_average_ospl
                where hour BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        leq_query_2 = '''
        SELECT
                            time_bucket_gapfill('1 day', d.day) as ccreated_datetime,
                            d.device_id as device_id,
                            10 * log((15 * power(10.0, avg(d.leq )/ 10.0) +9 * power(10.0, (avg(n.leq) + 10) / 10.0)) / 24.0) AS leq,
                            LEAST(avg(d.leq_min),avg(n.leq_min)) as leq_min,
                            GREATEST(avg(d.leq_max),avg(n.leq_max)) as leq_max
                        FROM
                            daytime_leq d
                        JOIN
                            nighttime_leq n ON d.device_id = n.device_id AND time_bucket_gapfill('1 day', d.day) = time_bucket_gapfill('1 day', (n.day+ interval '2 hours')) 
                        WHERE
                            d.day >= %s AND d.day < %s AND d.device_id = %s
                        GROUP BY
                        ccreated_datetime,d.device_id
                        ORDER BY
						ccreated_datetime desc
        '''
        leq_query_23 = '''
        SELECT
                time_bucket_gapfill('1 day', day) AS ccreated_datetime,
                device_id,
                avg(leq) as leq,
                avg(leq_min) as leq_min,
                avg(leq_max) as leq_max
                FROM nighttime_leq
                where day BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        leq_query_7 = '''
        SELECT
                time_bucket_gapfill('1 day', day) AS ccreated_datetime,
                device_id,
                avg(leq) as leq,
                avg(leq_min) as leq_min,
                avg(leq_max) as leq_max
                FROM daytime_leq
                where day BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        opsga_query_0 = '''
        SELECT
                time_bucket_gapfill('30 minutes', created_datetime) AS ccreated_datetime,
                device_id,
                avg(no) as no,
                avg(so2) as so2,
                avg(no2) as no2,
                avg(co) as co,
                avg(flow) as flow,
                avg(o2) as o2,
                avg(h2s) as h2s,
                avg(dust) as dust,
                avg(temperature) as temperature,
                avg(amb) as amb
                FROM device_opsga
                where created_datetime BETWEEN %s and %s and device_id= %s
                GROUP BY ccreated_datetime,device_id
                ORDER BY ccreated_datetime DESC
        '''
        kit_query_0 = '''
        SELECT
                time_bucket_gapfill('3 minutes', created_datetime) as ccreated_datetime,
                device_id,
                device,
                avg(pressure) as pressure,
                avg(spl) as spl,
                avg(voc) as voc
                FROM device_kit
                where created_datetime BETWEEN %s and %s and device_id= %s and device = %s
                GROUP BY ccreated_datetime,device_id,device
                ORDER BY ccreated_datetime DESC
        '''
        
        kit_query_1 = '''
        SELECT
                time_bucket_gapfill('1 hour', hour) as ccreated_datetime,
                device_id,
                device,
                avg(pressure_avg) as pressure,
                avg(spl_avg) as spl,
                avg(voc_avg) as voc
                FROM hourly_average_kit
                where hour BETWEEN %s and %s and device_id= %s and device = %s
                GROUP BY ccreated_datetime,device_id,device
                ORDER BY ccreated_datetime DESC
        '''
        serializer_obj = {
        'SAPA': [sapa_query_0,sapa_query_1,sapa_query_2,sapa_query_12,sapa_query_24],
        'OSPM': [ospm_query_0,ospm_query_1,ospm_query_2,ospm_query_12,ospm_query_24], 
        'ESPS': [esps_query_0,esps_query_1,esps_query_2,esps_query_12,esps_query_24],
        'SATA': [sata_query_0,sata_query_1,sata_query_2],
        'OSPL': [ospl_query_0,], 
        'LEQ' : [ospl_query_0,leq_query_1,leq_query_2,leq_query_23,leq_query_7],
        'OPSGA':[opsga_query_0],
        'KIT':[kit_query_0,kit_query_1],
        'SATA2':[sata2_query_0 ]
     
        }
        if device =='LEQ' or device == 'KIT':
            list_params = [start_date,end_date,id]
            if device == 'KIT':
                device_type = int(self.request.GET.get('device_type'))
                list_params.append(device_type)
            
            with connections['default'].cursor() as cursor:
                cursor.execute(serializer_obj[device][int(granularity)],list_params)
                columns = [col[0] for col in cursor.description]
                result = [
                    dict(zip(columns, row)) for row in cursor.fetchall()
                ]
                return result
                
        model_name_abstract = f'Device_{device}_Abstract'
        model_name= f'Device_{device}'
        query_name = f'{device.lower()}_query_{granularity}'
        Model_Abstract = apps.get_model('payesh', model_name_abstract)
        Model= apps.get_model('payesh', model_name)
        return Model_Abstract.objects.raw(serializer_obj[device][int(granularity)],[start_date,end_date,str(id)])
        
            
    def get_serializer_class(self):
        serializer_obj = {
        'SAPA': SAPAserializer_new,
        'OSPM': OSPMserializer_new,  
        'ESPS': ESPSserializer_new, 
        'SATA': SATAserializer_new,
        'SATA2': SATA2serializer_new,
        'OSPL': OSPLserializer_new,
        'OPSGA': OPSGAserializer_new,
        'LEQ' : LEQserializer,
        'KIT' : KITserializer,
     
        }
        device = self.kwargs["device"]
    
        return serializer_obj[device]
        
    def get_serializer_context(self):
        """Add granularity to serializer context."""
        context = super().get_serializer_context()
        granularity = int(self.kwargs["granularity"])
        context["granularity"] = granularity
        return context
    
              
class DevicesTestListView(ListAPIView):
    permission_classes = (IsAuthenticated,)
    authentication_classes=(TokenAuthentication,JWTAuthentication,)
    serializer_class = SAPAserializer_new
    
    def get_serializer_class(self):
        device = self.kwargs["device"]
        if device == 'SATA2':
            return SATA2serializer_new
        else:
            return self.serializer_class
            
    def get_queryset(self):
        
        start_date_str = self.request.GET.get('start_date', (datetime.now() - timedelta(days=60)).strftime('%Y-%m-%d %H:%M:%S'))
        end_date_str = self.request.GET.get('end_date', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
        
        device = self.kwargs["device"]
        device_id=int(self.kwargs["device_id"])
        

        
        sql = '''
            SELECT created_datetime as ccreated_datetime,* from device_test 
            where created_datetime BETWEEN %s and %s and device_id = %s and device = %s 
            ORDER BY created_datetime DESC
                
        '''
        if device == 'SATA2':
            sql = '''
            SELECT created_datetime as ccreated_datetime,* from device_test 
            where created_datetime BETWEEN %s and %s and device_id = %s and device = %s 
            ORDER BY created_datetime DESC
                
            '''
            return Device_SATA2_Abstract.objects.raw(sql,[start_date,end_date,device_id,device])
            
       
       
        return Device_SAPA.objects.raw(sql,[start_date,end_date,device_id,device])
        




@api_view(["GET","POST"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataTestCar(request):
    bnzn_101= BNZN_101.objects.last()
    bnzn_102= BNZN_102.objects.last()
   
    
    list_bnzn =[bnzn_101, bnzn_102]
    list_show_bnzn=[]
    for item in list_bnzn:
          if item:
              list_show_bnzn.append(item)
  
              
    serializer_bnzn = TestBNZNserializer(list_show_bnzn,many=True)

    return Response(
        {
            "BNZN": serializer_bnzn.data,

        }
    )

def calculate_leq(data, n):
    # Convert data to NumPy array
    # sum(10 ** (Li / 10) for Li in Li_values
    total_sum = 0
    if data == []:
        return 0
    else:
        for i in range(len(data)):
            sum_spl=(np.power(10,data[i]/ 10))
            total_sum += sum_spl
            # print(f"{i} value:{data[i]} sum_spl={sum_spl} total_sum:{total_sum}")
        leq = 10 * np.log10((1/n)*float(total_sum))
        return leq
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated]) 
def ospl_leq(request):
    # Get query parameters with default values for the date range
    granularity = int(request.GET.get("granularity"))
    
    if granularity == 1 :

        raw_sql_query = """
            SELECT distinct on (device_id)
                hour as ccreated_datetime,
                device_id,
                leq,
                temperature_avg as temperature_min,
                humidity_avg,
                pressure_amb_avg
            FROM
                hourly_average_ospl
            order by device_id desc,ccreated_datetime desc
        """
    elif granularity == 2:
        raw_sql_query = """
        
            SELECT distinct on (d.device_id)
                            d.day as ccreated_datetime,
                            d.device_id as device_id,
                            10 * log((15 * power(10.0, d.leq / 10.0) +9 * power(10.0, (n.leq+ 10) / 10.0)) / 24.0) AS leq,
                            LEAST(d.leq_min,n.leq_min) as leq_min,
                            GREATEST(d.leq_max,n.leq_max) as leq_max
                        FROM
                            daytime_leq d
                        JOIN
                            nighttime_leq n ON d.device_id = n.device_id AND  d.day = (n.day+ interval '2 hours')
                        ORDER BY
						 device_id desc,ccreated_datetime desc
        """
    elif granularity == 23 :
        raw_sql_query = """
            SELECT distinct on (device_id)
                day as ccreated_datetime,
                device_id,
                leq,
                leq_min,
                leq_max
            FROM
                nighttime_leq
            order by device_id desc,ccreated_datetime desc
        """
    elif granularity == 7 :
        raw_sql_query = """
            SELECT distinct on (device_id)
                day as ccreated_datetime,
                device_id,
                leq,
                leq_min,
                leq_max
            FROM
                daytime_leq
            order by device_id desc,ccreated_datetime desc
        """
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(raw_sql_query)
            columns = [col[0] for col in cursor.description]
            result = [
                dict(zip(columns, row)) for row in cursor.fetchall()
            ]
            
            serialized_ospl = LEQserializer(result, many=True)
            return Response(
                {
                'device': 'OSPL',
                'data': serialized_ospl.data
                }
            )

    except Exception  as e:
        # return Response(str(e))
        return Response('error')

@api_view(["GET","POST"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def display_information(request):
    information = DeviceInfo.objects.filter(is_active=True).order_by(Lower('province').asc(),Lower('city').asc(),Lower('stationName').asc())
    serialzer_info = DeviceInfoSerializer(information, many=True)


    return Response(
        {
            "results": serialzer_info.data,

        }
    )

@api_view(["GET","POST"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated])
def display_informationTest(request):
    information = DeviceInfo.objects.filter(is_test=True,is_active = True).order_by(Lower('province').asc(),Lower('city').asc(),Lower('stationName').asc())
    serialzer_info = DeviceInfoSerializer(information, many=True)


    return Response(
        {
            "results": serialzer_info.data,

        }
    )


    
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataSound_3minutes(request):
    raw_sql_query_1 = f"""
        select time_bucket('5 minutes', created_datetime) AS minutee,device_id,leq, pressure,temperature,humidity from device_ospl where device_id = %s order by created_datetime desc limit 1
    """
    processed_data_ospl =[]
    try:
        with connections['default'].cursor() as cursor:
            for i in  DeviceInfo.objects.filter(device="OSPL",is_active= True).values_list("device_id",flat=True):
                try:
                    cursor.execute(raw_sql_query_1,[str(i)])
                    row = cursor.fetchone()
                    processed_data_ospl.append({
                        'created_datetime': row[0],
                        'device_id': row[1],
                        'spl':row[2],
                        'pressure_amb':row[3],
                        'temperature':row[4],
                        'humidity':row[5],
                    })
                except Exception as e:
                     continue
            
            return Response(
                {
                    "OSPL": processed_data_ospl,
                }
            )
    except OperationalError as e:
        return Response('there is problem')




@method_decorator(ensure_csrf_cookie, name='dispatch')
class GetCSRFToken(APIView):
    permission_classes = (permissions.AllowAny, )
    authentication_classes = []

    def get(self, request, format=None):
        return Response({ 'success': 'CSRF cookie set' })










