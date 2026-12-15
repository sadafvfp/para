from django.shortcuts import render
import os
import requests
import json
from django.http import HttpResponse, HttpResponseNotFound
from .models import *
from django_jalali.db.models import datetime as jdatetime
import math
from datetime import datetime as dtt, timedelta
from django.db import connections, OperationalError
from django.apps import apps
from django.db.utils import IntegrityError as jIntegrityError
from paraPayesh.AQICalculator import AQICalculator
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.generics import ListAPIView,ListCreateAPIView
from rest_framework.pagination import PageNumberPagination
from .models import TestSensorData
from .serializers import *
import logging
from django.conf import settings

logger = logging.getLogger("web")

VERIFY_SSL= bool(int(os.environ.get("VERIFY_SSL",0)))
class SensorDataAPI(APIView):
    def post(self, request):
        serializer = TestSensorDataSerializer(data={"data": request.data})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request):
        queryset = TestSensorData.objects.all().order_by("-created_at")
        serializer = TestSensorDataSerializer(queryset, many=True)
        return Response(serializer.data)


class OSPLPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class OSPLC1APIView(ListCreateAPIView):
    queryset = OSPLC1.objects.all().order_by("-created_at")
    serializer_class = OSPLC1Serializer
    pagination_class = OSPLPagination

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data={"data": request.data})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
        
class PHmeterAPIView(ListCreateAPIView):
    queryset = PHmeter.objects.all().order_by("-created_datetime")
    serializer_class = PHmeterSerializer
    pagination_class = OSPLPagination

    # def create(self, request, *args, **kwargs):
    #     serializer = self.get_serializer(data={request.data})
    #     serializer.is_valid(raise_exception=True)
        
    #     serializer.save()
    #     return Response(serializer.data, status=status.HTTP_201_CREATED)
# class OSPLC1APIView(APIView):
#     def post(self, request):
#         serializer = OSPLC1Serializer(data={"data": request.data})
#         if serializer.is_valid():
#             serializer.save()
#             return Response(serializer.data, status=status.HTTP_201_CREATED)
#         return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

#     def get(self, request):
#         queryset = OSPLC1.objects.all().order_by("-created_at")
#         serializer = OSPLC1Serializer(queryset, many=True)
#         return Response(serializer.data)

    

def validate_and_insert(
    params, boundaries, sql_query, suspicious_sql_query, device_name
):
    suspicious_data = False
    for index, (param, boundary) in enumerate(zip(params, boundaries)):
        # print(param, boundary)
        if boundary is not None and param is not None:
            if param < boundary[0] or param > boundary[1]:
                suspicious_data = True
                # print(param, suspicious_data)
                break

    try:
        with connections["default"].cursor() as cursor:
            if suspicious_data:
                # Insert into device_sus
                cursor.execute(suspicious_sql_query, [device_name] + params)
            else:
                # Normal insert
                cursor.execute(sql_query, params)
    except OperationalError as e:
        print({"error": str(e)})


def saveOPEDA(model, requestt):
    opeda = model(
        tsp=float(requestt.GET.get("tsp")),
        flow=float(requestt.GET.get("flow")) * (math.pi) * 0.25 / 10,
        pressure=float(requestt.GET.get("pressure")) / 100,
    )
    opeda.save()


def saveBNZN(model, requestt):
    bnzn = model(
        B=float(requestt.GET.get("B")),
        temp=float(requestt.GET.get("temp")),
        CO=float(requestt.GET.get("CO")),
        press=float(requestt.GET.get("press")),
    )
    bnzn.save()


def saveKit_hava(model, requestt):
    kit = model(
        device_id=float(requestt.GET.get("name")),
        spl=float(requestt.GET.get("spl")),
        device=float(requestt.GET.get("dvc")),
        pressure=float(requestt.GET.get("press")),
        voc=float(requestt.GET.get("voc")),
    )
    kit.save()


def safe_float(value, divisor=1):
    try:
        return float(value) / divisor
    except (TypeError, ValueError):
        return None


def saveOPSGA_raw(requestt):
    sql_query = """
    INSERT INTO device_opsga (device_id,created_datetime,no2, no,so2,co,flow,o2,h2s,dust,temperature,amb)
    VALUES (%s, %s, %s, %s, %s,%s,%s, %s, %s,%s,%s, %s)
    """
    params = [
        int(requestt.GET.get("name")),  # device_id
        dtt.now(),  # created_datetime
        safe_float(requestt.GET.get("no2"), divisor=10),  # no2
        safe_float(requestt.GET.get("no")),  # no
        safe_float(requestt.GET.get("so2")),  # so2
        safe_float(requestt.GET.get("co")),  # co
        safe_float(requestt.GET.get("flow")),  # flow
        safe_float(requestt.GET.get("o2"), divisor=100),  # o2
        safe_float(requestt.GET.get("h2s")),  # h2s
        safe_float(requestt.GET.get("dust")),  # dust
        safe_float(requestt.GET.get("temperature")),  # temperature
        safe_float(requestt.GET.get("amb"), divisor=10),  # amb
    ]
    # boundaries =[
    # None,
    # None,
    # (0,205),
    # (0,5100),
    # (0,)

    # ]

    # validate_and_insert(params, boundaries, sql_query, suspicious_sql_query, "OPSGA")

    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({"error": str(e)})


def saveKit_hava_raw(requestt):
    sql_query = """
    INSERT INTO device_kit (device_id,created_datetime,device, pressure, voc,spl)
    VALUES (%s, %s, %s, %s, %s,%s)
    """
    suspicious_sql_query = """
    INSERT INTO device_sus (device,device_id, created_datetime, so2, no2,pm25,pm10)
    VALUES (%s, %s, %s, %s, %s,%s , %s)
    """
    boundaries = [
        None,
        None,
        None,
        (0, 120),
        (0, 21),
        (25, 145),
    ]

    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("dvc")),
        float(requestt.GET.get("press")),
        float(requestt.GET.get("voc")),
        float(requestt.GET.get("spl")),
    ]

    # try:
    #     with connections['default'].cursor() as cursor:
    #         cursor.execute(sql_query, params)
    # except OperationalError as e:
    #     print({'error': str(e)})
    validate_and_insert(params, boundaries, sql_query, suspicious_sql_query, "KITHAVA")


def saveSAPA_raw(requestt):
    sql_query = """
    INSERT INTO device_sapa (device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s , %s)
    """

    suspicious_sql_query = """
    INSERT INTO device_sus (device,device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s , %s , %s)
    """
    boundaries = [
        None,
        None,
        (0,1000),
        (0,1000),
        (-45, 95),
        (0, 1100),
        (0, 1100),
        (0, 1100),
        (0, 13000),
        (0, 100),
    ]
    device_id = int(requestt.GET.get("name"))
    divisor_pm10 = 1
    divisor_pm25 = 1

    if device_id == 138:
        divisor_pm10 = 1.65
        divisor_pm25 = 2.22
    params = [
        device_id,
        dtt.now(),
        float(requestt.GET.get("pm25"))*divisor_pm25,
        float(requestt.GET.get("pm10"))*divisor_pm10,
        float(requestt.GET.get("temperature")),
        float(requestt.GET.get("o3")),
        float(requestt.GET.get("no2")),
        float(requestt.GET.get("so2")),
        float(requestt.GET.get("co")),
        float(requestt.GET.get("humidity")),
    ]
    validate_and_insert(params, boundaries, sql_query, suspicious_sql_query, "SAPA")


def saveSATA2_raw(requestt):
    sql_query = """
    INSERT INTO device_sata2 (device_id,created_datetime,solar_radiation, temperature, humidity, rain, snow, evaporation, wind_speed, wind_direction,soil_temperature,soil_moisture)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s , %s,%s,%s)
    """
    device_id = int(requestt.GET.get("name"))
    solar_radiation = safe_float(requestt.GET.get("solar_radiation"))
    params = [
        device_id,
        dtt.now(),
        solar_radiation * 100 if device_id == 104 else solar_radiation ,
        safe_float(requestt.GET.get("temperature")),
        safe_float(requestt.GET.get("humidity")),
        safe_float(requestt.GET.get("rain")),
        safe_float(requestt.GET.get("snow")),
        safe_float(requestt.GET.get("evaporation")),
        safe_float(requestt.GET.get("wind_speed")),
        safe_float(requestt.GET.get("wind_direction")),
        safe_float(requestt.GET.get("soil_temperature")),
        safe_float(requestt.GET.get("soil_moisture")),
    ]
    # validate_and_insert(params, boundaries, sql_query, suspicious_sql_query, "SAPA")
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({"error": str(e)})


def saveTest_raw(requestt, device):
    sql_query = """
    INSERT INTO device_test (device,device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s ,%s,%s)
    """

    params = [
        device,
        int(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm25")) if requestt.GET.get("pm25") else None,
        float(requestt.GET.get("pm10")) if requestt.GET.get("pm10") else None,
        (
            float(requestt.GET.get("temperature"))
            if requestt.GET.get("temperature")
            else None
        ),
        float(requestt.GET.get("o3")) if requestt.GET.get("o3") else None,
        float(requestt.GET.get("no2")) if requestt.GET.get("no2") else None,
        float(requestt.GET.get("so2")) if requestt.GET.get("so2") else None,
        float(requestt.GET.get("co")) if requestt.GET.get("co") else None,
        float(requestt.GET.get("humidity")) if requestt.GET.get("humidity") else None,
    ]
    if device == "OSPL":
        params = [
            device,
            int(requestt.GET.get("name")),
            dtt.now(),
            None,
            float(requestt.GET.get("pm10")) if requestt.GET.get("pm10") else None,
            float(requestt.GET.get("temp")) if requestt.GET.get("temp") else None,
            None,
            float(requestt.GET.get("no2")) if requestt.GET.get("no2") else None,
            None,
            None,
            float(requestt.GET.get("hum")) if requestt.GET.get("hum") else None,
        ]
    elif device == "KITHAVA":
        params = [
            device,
            int(requestt.GET.get("name")),
            dtt.now(),
            float(requestt.GET.get("voc")) if requestt.GET.get("voc") else None,
            float(requestt.GET.get("spl")) if requestt.GET.get("spl") else None,
            float(requestt.GET.get("temp")) if requestt.GET.get("temp") else None,
            None,
            float(requestt.GET.get("press")) if requestt.GET.get("press") else None,
            float(requestt.GET.get("dvc")) if requestt.GET.get("dvc") else None,
            None,
            float(requestt.GET.get("hum")) if requestt.GET.get("hum") else None,
        ]
    elif device == "OPSGA":
        sql_query = """
                    INSERT INTO device_test (device,device_id,created_datetime,no2, no, so2, co, flow, o2, h2s, dust,temperature,amb)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s ,%s,%s ,%s,%s)
                """
        params = [
            device,
            int(requestt.GET.get("name")),  # device_id
            dtt.now(),  # created_datetime
            safe_float(requestt.GET.get("no2"), divisor=10),  # no2
            safe_float(requestt.GET.get("no")),  # no
            safe_float(requestt.GET.get("so2")),  # so2
            safe_float(requestt.GET.get("co")),  # co
            safe_float(requestt.GET.get("flow")),  # flow
            safe_float(requestt.GET.get("o2"), divisor=100),  # o2
            safe_float(requestt.GET.get("h2s")),  # h2s
            safe_float(requestt.GET.get("dust")),  # dust
            safe_float(requestt.GET.get("temperature")),  # temperature
            safe_float(requestt.GET.get("amb"), divisor=10),  # amb
        ]
    elif device == "SATA2":
        sql_query = """
                    INSERT INTO device_test (device,device_id,created_datetime,solar_radiation, rain, snow, evaporation, wind_speed, wind_direction, soil_temperature, soil_moisture,temperature,humidity)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s ,%s,%s ,%s,%s)
                """
        params = [
            device,
            int(requestt.GET.get("name")),  # device_id
            dtt.now(),  # created_datetime
            safe_float(requestt.GET.get("solar_radiation")),
            safe_float(requestt.GET.get("rain")),
            safe_float(requestt.GET.get("snow")),
            safe_float(requestt.GET.get("evaporation")),
            safe_float(requestt.GET.get("wind_speed")),
            safe_float(requestt.GET.get("wind_direction")),
            safe_float(requestt.GET.get("soil_temperature")),
            safe_float(requestt.GET.get("soil_moisture")),
            safe_float(requestt.GET.get("temperature")),  # temperature
            safe_float(requestt.GET.get("humidity")),
        ]

    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({"error": str(e)})


def get_query_value(request, *names):
    for name in names:
        value = request.GET.get(name)

        if value is not None and value != "":
            return float(value)

    return None

# def is_suspicius(params, boundaries):
#     suspicious_data = False
#     for index, (param, boundary) in enumerate(zip(params, boundaries)):
#         # print(param, boundary)
#         if boundary is not None and param is not None:
#             if param < boundary[0] or param > boundary[1]:
#                 suspicious_data = True
#                 # print(param, suspicious_data)
#                 break
#     return suspicious_data
    
# def saveModel_raw(params,boundaries,sql_query,device_status):   
#     data_flag = 0
#     if device_status ==1:
#         data_flag=1
        
#     if is_suspicius(params,boundaries) and data_flag == 0:
#         data_flag=2
        
#     with connections["default"].cursor() as cursor:
#         cursor.execute(sql_query, params+[data_flag])

# def saveOSPL_raw(params,device_status=0):
#     sql_query = """
#     INSERT INTO device_ospl (device_id,created_datetime,leq,temperature,pressure, humidity,spl_min,spl_max,spl,status_flag)
#     VALUES (%s, %s, %s, %s, %s, %s ,%s, %s, %s, %s)
#     """
#     boundaries = [
#             None,
#             None,
#             (20, 145),
#             (-45, 95),
#             (0, 120),
#             (0, 100),
#             (20, 145),
#             (20, 145),
#             (20, 145)
            
#         ]
    
#     saveModel_raw(params,boundaries,sql_query,device_status)
    


def saveOSPM_raw(requestt):
    sql_query = """
    INSERT INTO device_ospm (device_id,created_datetime,pm25, pm10, temperature, humidity)
    VALUES (%s, %s, %s, %s, %s, %s)
    """
    suspicious_sql_query = """
    INSERT INTO device_sus (device,device_id,created_datetime,pm25, pm10, temperature, humidity)
    VALUES (%s, %s,%s, %s, %s, %s, %s)
    """
    boundaries = [
        None,
        None,
        (0, 1000),
        (0, 1000),
        (-45, 95),
        (0, 100),
    ]
    
    device_id =int(requestt.GET.get("name"))
    pm10 = float(requestt.GET.get("pm10"))
    pm25=float(requestt.GET.get("pm25"))
    
    divisor_pm10 = 1
    divisor_pm25 = 1

    if device_id == 143:
        divisor_pm10 = 1.75
        divisor_pm25 = 2.2

    elif device_id == 144:
        divisor_pm10 = 1.3
        divisor_pm25 = 2.2
        
    elif device_id ==124:
        if 400< pm10 <500:
            divisor_pm10=0.9
        elif 500 <= pm10 < 1000:
            divisor_pm10=0.7
        if 400< pm25 <500:
            divisor_pm25=0.9
        elif 500 <= pm25 < 1000:
            divisor_pm25=0.7

    params = [
        device_id,
        dtt.now(),
        pm25*divisor_pm25,
        pm10*divisor_pm10,
        float(requestt.GET.get("temperature")),
        float(requestt.GET.get("humidity")),
    ]
    validate_and_insert(params, boundaries, sql_query, suspicious_sql_query, "OSPM")
    # try:
    #     with connections['default'].cursor() as cursor:
    #         cursor.execute(sql_query, params)
    # except OperationalError as e:
    #     print({'error': str(e)})


def saveESPS_raw(requestt):
    sql_query = """
    INSERT INTO device_esps (device_id,created_datetime,pm25, pm10, temperature, humidity)
    VALUES (%s, %s, %s, %s, %s, %s)
    """
    suspicious_sql_query = """
    INSERT INTO device_sus (device,device_id,created_datetime,pm25, pm10, temperature, humidity)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    """
    boundaries = [
        None,
        None,
        (0, 1000),
        (0, 1000),
        (-45, 95),
        (0, 100),
    ]
    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm25")),
        float(requestt.GET.get("pm10")),
        float(requestt.GET.get("temperature")),
        float(requestt.GET.get("humidity")),
    ]
    validate_and_insert(params, boundaries, sql_query, suspicious_sql_query, "ESPS")

    # try:
    #     with connections['default'].cursor() as cursor:
    #         cursor.execute(sql_query, params)
    # except OperationalError as e:
    #     print({'error': str(e)})


def saveSATA_raw(requestt):
    sql_query = """
    INSERT INTO device_sata (device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity,pressure,spl,tvoc,windDirection,windSpeed)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s , %s, %s, %s, %s, %s, %s)
    """
    # suspicious_sql_query = """
    # INSERT INTO device_sus (device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity)
    # VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s , %s)
    # """
    # boundaries = [
    #     None,
    #     None,
    #     (0,31000),
    #     (0, 31000),
    #     (-45, 95),
    #     (0, 1100),
    #     (0, 1100),
    #     (0, 1100),
    #     (0, 13000),
    #     (0, 100),
    # ]

    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm25")),
        float(requestt.GET.get("pm10")),
        float(requestt.GET.get("T")),
        float(requestt.GET.get("o3")),
        float(requestt.GET.get("no2")),
        float(requestt.GET.get("so2")),
        float(requestt.GET.get("co")),
        float(requestt.GET.get("H")),
        float(requestt.GET.get("P")),
        float(requestt.GET.get("spl")),
        float(requestt.GET.get("B")),
        float(requestt.GET.get("D")),
        float(requestt.GET.get("V")),
    ]
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({"error": str(e)})


# get starts(inserting to db)


def get_ESPS_new(request):
    name = int(request.GET.get("name"))
    device_info = DeviceInfo.objects.filter(device="ESPS", device_id=name).first()
    if device_info is not None:
        if not device_info.is_test:
            if Device_ESPS.objects.filter(device_id=name).last():
                last_data_before = Device_ESPS.objects.raw(
                    f""" select created_datetime from device_esps where device_id= {name} order by created_datetime desc limit 1 """
                )[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before >= timedelta(minutes=1):
                    saveESPS_raw(request)
                    if device_info.interpolate:
                        last_data_after = Device_ESPS.objects.raw(
                            f""" select created_datetime from device_esps where device_id= {name} order by created_datetime desc limit 1 """
                        )[0].created_datetime + timedelta(microseconds=1)
                        if (
                            timedelta(minutes=3)
                            < last_data_after - last_data_before
                            <= timedelta(hours=4)
                        ):
                            sql_query_1 = f"""
                            SELECT
                                time_bucket_gapfill(
                                    '3 minutes', created_datetime) AS hourr,
                                    device_id,
                                    interpolate(avg(pm10)),
                                    interpolate(avg(pm25)),
                                    interpolate(avg(humidity)),
                                    interpolate(avg(temperature))
                                    from device_esps
                            WHERE created_datetime between %s and %s and device_id= %s
                            group by hourr,device_id
                            """
                            sql_query_2 = """
                            INSERT INTO device_esps (created_datetime, device_id, pm10, pm25, humidity, temperature)
                            values(%s,%s,%s,%s,%s,%s)
                            """
                            params = [last_data_before, last_data_after, name]

                            with connections["default"].cursor() as cursor:
                                cursor.execute(sql_query_1, params)
                                results = cursor.fetchall()

                                for row in results:
                                    try:
                                        args = [
                                            row[0],
                                            row[1],
                                            row[2],
                                            row[3],
                                            row[4],
                                            row[5],
                                        ]
                                        cursor.execute(sql_query_2, args)
                                    except jIntegrityError as e:
                                        continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveESPS_raw(request)
                return HttpResponse("first row is inserted")
        else:
            # saveESPS_raw(request)
            saveTest_raw(request, "ESPS")
            return HttpResponse("row inserted successfully")

    else:
        return HttpResponseNotFound("wrong name")


def get_OSPM_new(request):
    name = int(request.GET.get("name"))
    device_info = DeviceInfo.objects.filter(device="OSPM", device_id=name).first()
    if device_info is not None:
        if not device_info.is_test:

            if Device_OSPM.objects.filter(device_id=name).last():
                last_data_before = Device_OSPM.objects.raw(
                    f""" select created_datetime from device_ospm where device_id= {name} order by created_datetime desc limit 1 """
                )[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before >= timedelta(minutes=1):
                    saveOSPM_raw(request)
                    if device_info.interpolate:
                        last_data_after = Device_OSPM.objects.raw(
                            f""" select created_datetime from device_ospm where device_id= {name} order by created_datetime desc limit 1 """
                        )[0].created_datetime + timedelta(microseconds=1)
                        if (
                            timedelta(minutes=3)
                            < last_data_after - last_data_before
                            <= timedelta(hours=4)
                        ):
                            sql_query_1 = f"""
                            SELECT
                                time_bucket_gapfill(
                                    '3 minutes', created_datetime) AS hourr,
                                    device_id,
                                    interpolate(avg(pm10)),
                                    interpolate(avg(pm25)),
                                    interpolate(avg(humidity)),
                                    interpolate(avg(temperature))
                                    from device_ospm
                            WHERE created_datetime between %s and %s and device_id= %s
                            group by hourr,device_id
                            """
                            sql_query_2 = """
                            INSERT INTO device_ospm (created_datetime, device_id, pm10, pm25, humidity, temperature)
                            values(%s,%s,%s,%s,%s,%s)
                            """
                            params = [last_data_before, last_data_after, name]

                            with connections["default"].cursor() as cursor:
                                cursor.execute(sql_query_1, params)
                                results = cursor.fetchall()

                                for row in results:
                                    try:
                                        args = [
                                            row[0],
                                            row[1],
                                            row[2],
                                            row[3],
                                            row[4],
                                            row[5],
                                        ]
                                        cursor.execute(sql_query_2, args)
                                    except jIntegrityError as e:
                                        continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveOSPM_raw(request)
                return HttpResponse("first row is inserted")
        else:
            # saveOSPM_raw(request)
            saveTest_raw(request, "OSPM")
            return HttpResponse("row inserted successfully")
    else:
        return HttpResponseNotFound("wrong name")


def get_SAPA_new(request):
    name = int(request.GET.get("name"))
    if name in [117, 118, 119, 120, 121, 122, 123, 133]:
        # url = "https://air.shiraz.ir/ARM_Micro.php"
        url2 = "https://municipality-aqms.shiraz.ir/aqs/SAPA"
        header = settings.SHRZ_AUTH_TOKEN
        headers = {"Authorization": f"Api-Key {header}"}
        pm25 = float(request.GET.get("pm25"))
        pm10 = float(request.GET.get("pm10"))
        tmp = float(request.GET.get("temperature"))
        o3 = float(request.GET.get("o3"))
        no2 = float(request.GET.get("no2"))
        so2 = float(request.GET.get("so2"))
        co = float(request.GET.get("co"))
        rh = float(request.GET.get("humidity"))
        params2 = {
            "name": name,
            "pm10": pm10,
            "pm25": pm25,
            "o3": o3,
            "co": co,
            "no2": no2,
            "so2": so2,
            "temperature": tmp,
            "humidity": rh,
        }
        saveTest_raw(request, "SAPA")
        response2 = requests.get(url2, params=params2, headers=headers, timeout=5,verify=VERIFY_SSL)
        # pm10_aqi = round(AQICalculator.PM10(pm10), 2)
        # pm25_aqi = round(AQICalculator.PM25(pm25), 2)
        # so2_aqi = round(AQICalculator.SO2(so2), 2)
        # no2_aqi = round(AQICalculator.NO2(no2), 2)
        # o3_aqi = round(AQICalculator.O3(o3), 2)
        # co_aqi = round(AQICalculator.CO(co), 2)
        # aqi_values = [
        #     aqi
        #     for aqi in [pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi]
        #     if aqi is not None
        # ]
        # aqi = max(aqi_values)
        # params = {
        #     "code1": name - 100,
        #     "pm10": pm10,
        #     "pm25": pm25,
        #     "aqi": aqi,
        #     "tmp": tmp,
        #     "rh": rh,
        #     "o3": o3,
        #     "co": co,
        #     "no2": no2,
        #     "so2": so2,
        # }

        # response = requests.get(url, params=params)

        # logger.info(
        #     "Response from web: %s (Status Code: %s)",
        #     response.text,
        #     response.status_code,
        # )
        logger.info(
            "Response from dashboard: sapa %s : %s (Status Code: %s)",
            name,
            response2.text,
            response2.status_code,
        )
        return HttpResponse(response2.text)

    device_info = DeviceInfo.objects.filter(device="SAPA", device_id=name).first()
    if device_info is not None:
        if not device_info.is_test:
            if Device_SAPA.objects.filter(device_id=name).last():
                last_data_before = Device_SAPA.objects.raw(
                    f""" select created_datetime from device_sapa where device_id= {name} order by created_datetime desc limit 1 """
                )[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before >= timedelta(minutes=1):
                    saveSAPA_raw(request)
                    if device_info.interpolate:
                        last_data_after = Device_SAPA.objects.raw(
                            f""" select created_datetime from device_sapa where device_id= {name} order by created_datetime desc limit 1 """
                        )[0].created_datetime + timedelta(microseconds=1)
                        if (
                            timedelta(minutes=3)
                            < last_data_after - last_data_before
                            <= timedelta(hours=4)
                        ):
                            sql_query_1 = f"""
                            SELECT
                                time_bucket_gapfill(
                                    '3 minutes', created_datetime) AS hourr,
                                    device_id,
                                    interpolate(avg(pm10)),
                                    interpolate(avg(pm25)),
                                    interpolate(avg(humidity)),
                                    interpolate(avg(temperature)),
                                    interpolate(avg(so2)),
                                    interpolate(avg(no2)),
                                    interpolate(avg(o3)),
                                    interpolate(avg(co))
                                    from device_sapa
                            WHERE created_datetime between %s and %s and device_id= %s
                            group by hourr,device_id
                            """
                            sql_query_2 = """
                            INSERT INTO device_sapa (created_datetime, device_id, pm10, pm25, humidity, temperature,so2,no2,o3,co)
                            values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                            """
                            params = [last_data_before, last_data_after, name]

                            with connections["default"].cursor() as cursor:
                                cursor.execute(sql_query_1, params)
                                results = cursor.fetchall()

                                for row in results:
                                    try:
                                        args = [
                                            row[0],
                                            row[1],
                                            row[2],
                                            row[3],
                                            row[4],
                                            row[5],
                                            row[6],
                                            row[7],
                                            row[8],
                                            row[9],
                                        ]
                                        cursor.execute(sql_query_2, args)
                                    except jIntegrityError as e:
                                        continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveSAPA_raw(request)
                return HttpResponse("first row is inserted")
        else:
            # saveSAPA_raw(request)
            saveTest_raw(request, "SAPA")
            return HttpResponse("row inserted successfully")

    else:
        return HttpResponseNotFound("wrong name")


def get_SATA_new(request):
    name = int(request.GET.get("name"))
    device_info = DeviceInfo.objects.filter(device="SATA", device_id=name).first()
    if device_info is not None:
        if not device_info.is_test:

            if Device_SATA.objects.filter(device_id=name).last():
                last_data_before = Device_SATA.objects.raw(
                    f""" select created_datetime from device_sata where device_id= {name} order by created_datetime desc limit 1 """
                )[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before >= timedelta(minutes=1):
                    saveSATA_raw(request)
                    if device_info.interpolate:
                        last_data_after = Device_SATA.objects.raw(
                            f""" select created_datetime from device_sata where device_id= {name} order by created_datetime desc limit 1 """
                        )[0].created_datetime + timedelta(microseconds=1)
                        if (
                            timedelta(minutes=3)
                            < last_data_after - last_data_before
                            <= timedelta(hours=4)
                        ):
                            sql_query_1 = f"""
                            SELECT
                                time_bucket_gapfill(
                                    '3 minutes', created_datetime) AS hourr,
                                    device_id,
                                    interpolate(avg(pm10)),
                                    interpolate(avg(pm25)),
                                    interpolate(avg(humidity)),
                                    interpolate(avg(temperature)),
                                    interpolate(avg(so2)),
                                    interpolate(avg(no2)),
                                    interpolate(avg(o3)),
                                    interpolate(avg(co)),
                                    interpolate(avg(spl)),
                                    interpolate(avg(tvoc)),
                                    interpolate(avg(pressure)),
                                    interpolate(avg(windspeed)),
                                    interpolate(avg(winddirection))
                                    from device_sata
                            WHERE created_datetime between %s and %s and device_id= %s
                            group by hourr,device_id
                            """
                            sql_query_2 = """
                            INSERT INTO device_sata (created_datetime, device_id, pm10, pm25, humidity, temperature,so2,no2,o3,co,spl,tvoc,pressure,windspeed,winddirection)
                            values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                            """
                            params = [last_data_before, last_data_after, name]

                            with connections["default"].cursor() as cursor:
                                cursor.execute(sql_query_1, params)
                                results = cursor.fetchall()

                                for row in results:
                                    try:
                                        args = [
                                            row[0],
                                            row[1],
                                            row[2],
                                            row[3],
                                            row[4],
                                            row[5],
                                            row[6],
                                            row[7],
                                            row[8],
                                            row[9],
                                            row[10],
                                            row[11],
                                            row[12],
                                            row[13],
                                            row[14],
                                        ]
                                        cursor.execute(sql_query_2, args)
                                    except jIntegrityError as e:
                                        continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveSATA_raw(request)
                return HttpResponse("first row is inserted")
        else:
            # saveSATA_raw(request)
            saveTest_raw(request, "SATA")
            return HttpResponse("row inserted successfully")

    else:
        return HttpResponseNotFound("wrong name")


def is_suspicious(params, boundaries):
    for param, boundary in zip(params, boundaries):
        if boundary is not None and param is not None:
            if param < boundary[0] or param > boundary[1]:
                return True
    return False


def saveModel_raw(params, boundaries, sql_query, device_status):
    data_flag = 1 if device_status == 1 else 0
    if data_flag == 0 and is_suspicious(params, boundaries):
        data_flag = 2

    with connections["default"].cursor() as cursor:
        cursor.execute(sql_query, params + [data_flag])


def saveOSPL_raw(params, device_status=0):
    sql_query = """
        INSERT INTO device_ospl
            (device_id, created_datetime, leq, temperature, pressure,
             humidity, spl_min, spl_max, spl, status_flag)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    boundaries = [
        None,        # device_id
        None,        # created_datetime
        (20, 145),   # leq
        (-45, 95),   # temperature
        (0, 120),    # pressure
        (0, 100),    # humidity
        (20, 145),   # spl_min
        (20, 145),   # spl_max
        (20, 145),   # spl
    ]
    saveModel_raw(params, boundaries, sql_query, device_status)


EXTERNAL_OSPL_DEVICE_IDS = {118, 119, 120, 121, 122, 123, 124, 125}


def get_OSPL_new(request):
    name = int(request.GET.get("name"))
    created_datetime = dtt.now()
    params = [
        name,
        created_datetime,
        get_query_value(request, "pm10", "leq"),
        get_query_value(request, "temp", "temperature"),
        get_query_value(request, "no2", "pressure"),
        get_query_value(request, "hum", "humidity"),
        get_query_value(request, "min"),
        get_query_value(request, "max"),
        get_query_value(request, "spl"),
    ]

    if name in EXTERNAL_OSPL_DEVICE_IDS:
        headers = {"Authorization": f"Api-Key {settings.SHRZ_AUTH_TOKEN}"}
        params2 = {
            "name": name,
            "pm10": params[2],
            "no2": params[4],
            "temp": params[3],
            "hum": params[5],
        }

        saveTest_raw(request, "OSPL")
        saveOSPL_raw(params, 1)

        try:
            response2 = requests.get(
                "https://municipality-aqms.shiraz.ir/aqs/OSPL",
                params=params2,
                headers=headers,
                timeout=5,
                verify=VERIFY_SSL
            )
        except requests.RequestException as exc:
            logger.error("Failed to reach OSPL endpoint for %s: %s", name, exc)
            return HttpResponse("upstream request failed", status=502)

        logger.info(
            "Response from web: ospl %s : %s (Status Code: %s)",
            name, response2.text, response2.status_code,
        )
        return HttpResponse(response2.text)

    device = DeviceInfo.objects.filter(device="OSPL", device_id=name).first()
    if device is None:
        return HttpResponseNotFound("wrong device")

    if device.is_test:
        saveTest_raw(request, "OSPL")
        saveOSPL_raw(params, 1)
        return HttpResponse("test data added")

    last_rows = Device_OSPL.objects.raw(
        """
        SELECT created_datetime FROM device_ospl
        WHERE device_id = %s AND status_flag = 0
        ORDER BY created_datetime DESC LIMIT 1
        """,
        [name],
    )
    latest_data_datetime = list(last_rows)
    if not latest_data_datetime:
        saveOSPL_raw(params, 0)
        return HttpResponse("first row is inserted")

    latest_data_datetime = latest_data_datetime[0].created_datetime - timedelta(microseconds=1)
    gap = created_datetime - latest_data_datetime

    if gap < timedelta(minutes=2):
        return HttpResponse("less than 2 minutes")

    saveOSPL_raw(params, 0)
    return HttpResponse("done")
    #     else:
    #         saveOSPL_raw(request,0)
    #         sql_query_1 = f"""
    #                     SELECT
    #                     time_bucket_gapfill('3 minutes', created_datetime) AS hourr,
    #                     device_id,
    #                     interpolate(avg(leq)),
    #                     interpolate(avg(spl)),
    #                     interpolate(avg(spl_min)),
    #                     interpolate(avg(spl_max)),
    #                     interpolate(avg(pressure)),
    #                     interpolate(avg(humidity)),
    #                     interpolate(avg(temperature)),
    #                     status_flag
    #                     FROM device_ospl
    #                     WHERE created_datetime between %s and %s and device_id= %s and status_flag=1
    #                     group by hourr,device_id,status_flag
    #                     """
    #         sql_query_2 = """
    #         INSERT INTO device_ospl (created_datetime, device_id,leq, spl,spl_min,spl_max,pressure, humidity, temperature,status_flag)
    #         values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    #         """
    #         params = [last_data_before, created_datetime, name]

    #         with connections["default"].cursor() as cursor:
    #             cursor.execute(sql_query_1, params)
    #             results = cursor.fetchall()

    #             for row in results:
    #                 try:
    #                     args = [
    #                         row[0],
    #                         row[1],
    #                         row[2],
    #                         row[3],
    #                         row[4],
    #                         row[5],
    #                         row[6],
    #                         row[7],
    #                         row[8],
    #                         row[9],
    #                     ]
    #                     cursor.execute(sql_query_2, args)
    #                 except jIntegrityError as e:
    #                     continue
    #             else:
    #                 return HttpResponseNotFound("less than 3 minutes")

    #             return HttpResponse("Done")
    #         else:
    #             saveOSPL_raw(request,0)
    #             return HttpResponse("first row is inserted")
    #     else:
    #         # saveOSPL_raw(request)
    #         if name in [118, 119, 120, 121, 122, 123, 124, 125]:
    #             return HttpResponse("already inserted")
    #         saveTest_raw(request, "OSPL")
    #         saveOSPL_raw(request,1)
    #         return HttpResponse("row inserted successfully")

    # else:
    #     return HttpResponseNotFound("wrong name")


def get_SATA2(request):
    name = int(request.GET.get("name"))
    a = DeviceInfo.objects.filter(device="SATA2")
    if name in list(a.values_list("device_id", flat=True)):
        if not a.get(device_id=name).is_test:
            if Device_SATA2.objects.filter(device_id=name).last():
                last_data_before = Device_SATA2.objects.raw(
                    f""" select created_datetime from device_sata2 where device_id= {name} order by created_datetime desc limit 1 """
                )[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before >= timedelta(minutes=1):
                    saveSATA2_raw(request)
                    last_data_after = Device_SATA2.objects.raw(
                        f""" select created_datetime from device_sata2 where device_id= {name} order by created_datetime desc limit 1 """
                    )[0].created_datetime + timedelta(microseconds=1)
                    # if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                    #     sql_query_1= f'''
                    #     SELECT
                    #         time_bucket_gapfill(
                    #             '15 minutes', created_datetime) AS hourr,
                    #             device_id,
                    #             interpolate(avg(no)),
                    #             interpolate(avg(no2)),
                    #             interpolate(avg(so2)),
                    #             interpolate(avg(co)),
                    #             interpolate(avg(flow)),
                    #             interpolate(avg(o2)),
                    #             interpolate(avg(h2s)),
                    #             interpolate(avg(dust)),
                    #             interpolate(avg(temperature)),
                    #             interpolate(avg(amb))
                    #             from device_opsga
                    #     WHERE created_datetime between %s and %s and device_id= %s
                    #     group by hourr,device_id
                    #     '''
                    #     sql_query_2 = '''
                    #     INSERT INTO device_opsga(created_datetime, device_id, no, no2, so2, co,flow,o2,h2s,dust,temperature,amb)
                    #     values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    #     '''
                    #     params = [
                    #         last_data_before,
                    #         last_data_after,
                    #         name
                    #     ]

                    #     with connections['default'].cursor() as cursor:
                    #         cursor.execute(sql_query_1, params)
                    #         results= cursor.fetchall()

                    #         for row in results:
                    #             try:
                    #                 args= [
                    #                     row[0],
                    #                     row[1],
                    #                     row[2],
                    #                     row[3],
                    #                     row[4],
                    #                     row[5],
                    #                     row[6],
                    #                     row[7],
                    #                     row[8],
                    #                     row[9],
                    #                     row[10],
                    #                     row[11]
                    #                 ]
                    #                 cursor.execute(sql_query_2,args)
                    #             except jIntegrityError as e:
                    #                 continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveSATA2_raw(request)
                return HttpResponse("first row is inserted")
        else:
            saveTest_raw(request, "SATA2")
            return HttpResponse("row inserted successfully")

    else:
        return HttpResponseNotFound("wrong name")


def get_OPSGA(request):
    name = int(request.GET.get("name"))
    a = DeviceInfo.objects.filter(device="OPSGA")
    if name in list(a.values_list("device_id", flat=True)):
        if not a.get(device_id=name).is_test:
            if Device_OPSGA.objects.filter(device_id=name).last():
                last_data_before = Device_OPSGA.objects.raw(
                    f""" select created_datetime from device_opsga where device_id= {name} order by created_datetime desc limit 1 """
                )[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before >= timedelta(minutes=1):
                    saveOPSGA_raw(request)
                    last_data_after = Device_OPSGA.objects.raw(
                        f""" select created_datetime from device_opsga where device_id= {name} order by created_datetime desc limit 1 """
                    )[0].created_datetime + timedelta(microseconds=1)
                    # if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                    #     sql_query_1= f'''
                    #     SELECT
                    #         time_bucket_gapfill(
                    #             '15 minutes', created_datetime) AS hourr,
                    #             device_id,
                    #             interpolate(avg(no)),
                    #             interpolate(avg(no2)),
                    #             interpolate(avg(so2)),
                    #             interpolate(avg(co)),
                    #             interpolate(avg(flow)),
                    #             interpolate(avg(o2)),
                    #             interpolate(avg(h2s)),
                    #             interpolate(avg(dust)),
                    #             interpolate(avg(temperature)),
                    #             interpolate(avg(amb))
                    #             from device_opsga
                    #     WHERE created_datetime between %s and %s and device_id= %s
                    #     group by hourr,device_id
                    #     '''
                    #     sql_query_2 = '''
                    #     INSERT INTO device_opsga(created_datetime, device_id, no, no2, so2, co,flow,o2,h2s,dust,temperature,amb)
                    #     values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    #     '''
                    #     params = [
                    #         last_data_before,
                    #         last_data_after,
                    #         name
                    #     ]

                    #     with connections['default'].cursor() as cursor:
                    #         cursor.execute(sql_query_1, params)
                    #         results= cursor.fetchall()

                    #         for row in results:
                    #             try:
                    #                 args= [
                    #                     row[0],
                    #                     row[1],
                    #                     row[2],
                    #                     row[3],
                    #                     row[4],
                    #                     row[5],
                    #                     row[6],
                    #                     row[7],
                    #                     row[8],
                    #                     row[9],
                    #                     row[10],
                    #                     row[11]
                    #                 ]
                    #                 cursor.execute(sql_query_2,args)
                    #             except jIntegrityError as e:
                    #                 continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveOPSGA_raw(request)
                return HttpResponse("first row is inserted")
        else:
            # saveOPSGA_raw(request)
            saveTest_raw(request, "OPSGA")
            return HttpResponse("row inserted successfully")

    else:
        return HttpResponseNotFound("wrong name")


def get_KitHava(request):

    device_id = request.GET.get("name")
    device = request.GET.get("dvc")
    name = device_id + device
    device_info = DeviceInfo.objects.filter(
        device="KITHAVA", device_id=int(name)
    ).first()
    Model = KitHava

    if device_info is not None:
        if not device_info.is_test:
            if KitHava.objects.filter(device_id=int(device_id)).last():
                last_data_before = KitHava.objects.raw(
                    f""" select created_datetime from device_kit where device_id= {int(device_id)} and device = {int(device)} order by created_datetime desc limit 1 """
                )[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before >= timedelta(minutes=1):
                    saveKit_hava(Model, request)
                    saveKit_hava_raw(request)
                    if device_info.interpolate:
                        last_data_after = KitHava.objects.raw(
                            f""" select created_datetime from device_kit where device_id= {int(device_id)} and device = {int(device)} order by created_datetime desc limit 1 """
                        )[0].created_datetime + timedelta(microseconds=1)
                        if (
                            timedelta(minutes=3)
                            < last_data_after - last_data_before
                            <= timedelta(hours=4)
                        ):
                            sql_query_1 = """
                            SELECT
                                time_bucket_gapfill(
                                    '3 minutes', created_datetime) AS hourr,
                                    device_id,
                                    device,
                                    interpolate(avg(pressure)),
                                    interpolate(avg(voc)),
                                    interpolate(avg(spl))
                                    from device_kit
                            WHERE created_datetime between %s and %s and device_id= %s and device = %s
                            group by hourr,device_id,device
                            """
                            sql_query_2 = """
                            INSERT INTO device_kit (created_datetime, device_id, device, pressure, voc, spl)
                            values(%s,%s,%s,%s,%s,%s)
                            """
                            params = [
                                last_data_before,
                                last_data_after,
                                int(device_id),
                                int(device),
                            ]

                            with connections["default"].cursor() as cursor:
                                cursor.execute(sql_query_1, params)
                                results = cursor.fetchall()

                                for row in results:
                                    try:
                                        args = [
                                            row[0],
                                            row[1],
                                            row[2],
                                            row[3],
                                            row[4],
                                            row[5],
                                        ]
                                        cursor.execute(sql_query_2, args)
                                    except jIntegrityError as e:
                                        continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveKit_hava(Model, request)
                saveKit_hava_raw(request)
                return HttpResponse("first row is inserted")
        else:
            # saveKit_hava(Model, request)
            # saveKit_hava_raw(request)
            saveTest_raw(request, "KITHAVA")
            return HttpResponse("row inserted successfully")
    else:
        return HttpResponseNotFound("wrong name")


def get_BNZN(request):
    if int(request.GET.get("name")) == 101:

        if BNZN_101.objects.last():
            if dtt.now() - BNZN_101.objects.last().created_datetime >= timedelta(
                minutes=3
            ):
                saveBNZN(BNZN_101, request)
                return HttpResponse("last object is available")
        else:
            saveBNZN(BNZN_101, request)
            return HttpResponse("first row is inserted")
    elif int(request.GET.get("name")) == 102:

        if BNZN_102.objects.last():
            if dtt.now() - BNZN_102.objects.last().created_datetime >= timedelta(
                minutes=3
            ):
                saveOSPL(BNZN_102, request)
                return HttpResponse("last object is available")
        else:
            saveOSPL(BNZN_102, request)
            return HttpResponse("first row is inserted")
    else:

        return HttpResponseNotFound("wrong name")


def get_Estesna(request):
    estesna = Estesna(
        voc=float(request.GET.get("voc")),
        alcohol=float(request.GET.get("alcohol")),
        pressure=float(request.GET.get("pressure")),
    )
    estesna.save()
    return HttpResponse("inserted successfully")


def get_MultiGas(request):
    multigas = MultiGas(
        voc=float(request.GET.get("voc")),
        nh3=float(request.GET.get("nh3")),
        device_id=int(request.GET.get("name")),
        device = request.GET.get("device"),
    )
    multigas.save()
    return HttpResponse("inserted successfully")

class WeightingView(ListAPIView):

    permission_classes = []
    queryset = WeightingFactors
    authentication_classes = []
    serializer_class = WeightingFactorsSerializer

    def list(self, request, *args, **kwargs):
        device = request.query_params.get("device")
        device_id = request.query_params.get("device_id")

        if not device or not device_id:
            raise ValidationError("wrong inputs")

        queryset = WeightingFactors.objects.filter(
            device__device=device, device__device_id=int(device_id)
        )

        if not queryset.exists():
            raise ValidationError("No matching WeightingFactors found.")

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
    