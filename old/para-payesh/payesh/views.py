from django.shortcuts import render
import requests
import json
from django.http import HttpResponse, HttpResponseNotFound
from .models import *
from django_jalali.db.models import datetime as jdatetime
import math
from datetime import datetime as dtt , timedelta
from django.db import connections, OperationalError
from django.apps import apps
from django.db.utils import IntegrityError as jIntegrityError


def saveOPEDA(model, requestt):
    opeda = model(
        tsp=float(requestt.GET.get("tsp")),
        flow=float(requestt.GET.get("flow"))*(math.pi)*0.25/10,
        pressure=float(requestt.GET.get("pressure"))/100,
     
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
        idStation=float(requestt.GET.get("name")),
        spl=float(requestt.GET.get("spl")),
        device=float(requestt.GET.get("dvc")),
        pressure=float(requestt.GET.get("press")),
        voc=float(requestt.GET.get("voc"))
        
    
    )
    kit.save()
    
def saveOPSGA_raw(requestt):
    sql_query = """
    INSERT INTO device_opsga (device_id,created_datetime,no2, no,so2,co,flow,o2)
    VALUES (%s, %s, %s, %s, %s,%s,%s, %s)
    """
    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("no2"))/10,
        float(requestt.GET.get("no")),
        float(requestt.GET.get("so2")),
        float(requestt.GET.get("co")),
        float(requestt.GET.get("flow")),
        float(requestt.GET.get("o2"))/100,
    ]
    # Device_OPSGA.objects.raw(sql_query,params)
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 
    

    
def saveKit_hava_raw(requestt):
    sql_query = """
    INSERT INTO device_kit (device_id,created_datetime,device, pressure, voc,spl)
    VALUES (%s, %s, %s, %s, %s,%s)
    """

    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("dvc")),
        float(requestt.GET.get("press")),
        float(requestt.GET.get("voc")),
        float(requestt.GET.get("spl")),
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 
    
def saveSAPA_raw(requestt):
    sql_query = """
    INSERT INTO device_sapa (device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s , %s)
    """

    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm25")),
        float(requestt.GET.get("pm10")),
        float(requestt.GET.get("temperature")),
        float(requestt.GET.get("o3")),
        float(requestt.GET.get("no2")),
        float(requestt.GET.get("so2")),
        float(requestt.GET.get("co")),
        float(requestt.GET.get("humidity")),
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 
        
def saveTest_raw(requestt,device):
    sql_query = """
    INSERT INTO device_test (device,device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s ,%s,%s)
    """

    params = [
        device,
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm25")) if requestt.GET.get("pm25") else None,
        float(requestt.GET.get("pm10")) if requestt.GET.get("pm10") else None,
        float(requestt.GET.get("temperature")) if requestt.GET.get("temperature") else None,
        float(requestt.GET.get("o3")) if requestt.GET.get("o3") else None,
        float(requestt.GET.get("no2")) if requestt.GET.get("no2") else None,
        float(requestt.GET.get("so2")) if requestt.GET.get("so2") else None,
        float(requestt.GET.get("co")) if requestt.GET.get("co") else None,
        float(requestt.GET.get("humidity")) if requestt.GET.get("humidity") else None,
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 
        
def saveOSPL_raw(requestt):
    sql_query = """
    INSERT INTO device_ospl (device_id,created_datetime,spl,temperature,pressure_amb, humidity)
    VALUES (%s, %s, %s, %s, %s, %s)
    """

    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm10")),
        float(requestt.GET.get("temp")),
        float(requestt.GET.get("no2")),
        float(requestt.GET.get("hum")),
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 

def saveOSPM_raw(requestt):
    sql_query = """
    INSERT INTO device_ospm (device_id,created_datetime,pm25, pm10, temperature, humidity)
    VALUES (%s, %s, %s, %s, %s, %s)
    """

    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm25")),
        float(requestt.GET.get("pm10")),
        float(requestt.GET.get("temperature")),
        float(requestt.GET.get("humidity")),
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 

def saveESPS_raw(requestt):
    sql_query = """
    INSERT INTO device_esps (device_id,created_datetime,pm25, pm10, temperature, humidity)
    VALUES (%s, %s, %s, %s, %s, %s)
    """

    params = [
        float(requestt.GET.get("name")),
        dtt.now(),
        float(requestt.GET.get("pm25")),
        float(requestt.GET.get("pm10")),
        float(requestt.GET.get("temperature")),
        float(requestt.GET.get("humidity")),
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 
        
def saveSATA_raw(requestt):
    sql_query = """
    INSERT INTO device_sata (device_id,created_datetime,pm25, pm10, temperature, o3, no2, so2, co, humidity,pressure,spl,tvoc,windDirection,windSpeed)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s , %s, %s, %s, %s, %s, %s)
    """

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
        float(requestt.GET.get("V"))
      
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
    except OperationalError as e:
        print({'error': str(e)}) 

    
def get_ESPS_new(request):
    name = int(request.GET.get("name"))
    a=DeviceInfo.objects.filter(device="ESPS")
    if name in list(a.values_list("device_id",flat=True)):
        if not a.get(device_id=name).is_test:
            if Device_ESPS.objects.filter(device_id=name).last():
                last_data_before = Device_ESPS.objects.raw(f""" select created_datetime from device_esps where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before>= timedelta(minutes=3):
                    saveESPS_raw(request)
                    last_data_after = Device_ESPS.objects.raw(f""" select created_datetime from device_esps where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime + timedelta(microseconds=1)
                    if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                        sql_query_1= f'''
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
                        '''
                        sql_query_2 = '''
                        INSERT INTO device_esps (created_datetime, device_id, pm10, pm25, humidity, temperature)
                        values(%s,%s,%s,%s,%s,%s)
                        '''
                        params = [
                            last_data_before,
                            last_data_after,
                            name
                        ]

                        with connections['default'].cursor() as cursor:
                            cursor.execute(sql_query_1, params)
                            results= cursor.fetchall()

                            for row in results:
                                try:
                                    args= [
                                        row[0],
                                        row[1],
                                        row[2],
                                        row[3],
                                        row[4],
                                        row[5]
                                
                                    ]
                                    cursor.execute(sql_query_2,args)
                                except jIntegrityError as e:
                                    continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveESPS_raw(request)
                return HttpResponse("first row is inserted")
        else:
            saveESPS_raw(request)
            saveTest_raw(request,"ESPS")
            return HttpResponse("row inserted successfully")
            
    else:
        return HttpResponseNotFound("wrong name")


def get_OSPM_new(request):
    name = int(request.GET.get("name"))
    a=DeviceInfo.objects.filter(device="OSPM")
    if name in list(a.values_list("device_id",flat=True)):
        if not a.get(device_id=name).is_test:
        
            if Device_OSPM.objects.filter(device_id=name).last():
                last_data_before = Device_OSPM.objects.raw(f""" select created_datetime from device_ospm where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before>= timedelta(minutes=3):
                    saveOSPM_raw(request)
                    last_data_after = Device_OSPM.objects.raw(f""" select created_datetime from device_ospm where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime + timedelta(microseconds=1)
                    if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                        sql_query_1= f'''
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
                        '''
                        sql_query_2 = '''
                        INSERT INTO device_ospm (created_datetime, device_id, pm10, pm25, humidity, temperature)
                        values(%s,%s,%s,%s,%s,%s)
                        '''
                        params = [
                            last_data_before,
                            last_data_after,
                            name
                        ]

                        with connections['default'].cursor() as cursor:
                            cursor.execute(sql_query_1, params)
                            results= cursor.fetchall()

                            for row in results:
                                try:
                                    args= [
                                        row[0],
                                        row[1],
                                        row[2],
                                        row[3],
                                        row[4],
                                        row[5]
                                    ]
                                    cursor.execute(sql_query_2,args)
                                except jIntegrityError as e:
                                    continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveOSPM_raw(request)
                return HttpResponse("first row is inserted")
        else:
            saveOSPM_raw(request)
            saveTest_raw(request,"OSPM")
            return HttpResponse("row inserted successfully")
    else:
        return HttpResponseNotFound("wrong name")

def get_SAPA_new(request):
    name = int(request.GET.get("name"))
    a=DeviceInfo.objects.filter(device="SAPA")
    if name in list(a.values_list("device_id",flat=True)):
        if not a.get(device_id=name).is_test:
            if Device_SAPA.objects.filter(device_id=name).last():
                last_data_before = Device_SAPA.objects.raw(f""" select created_datetime from device_sapa where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before>= timedelta(minutes=3):
                    saveSAPA_raw(request)
                    last_data_after = Device_SAPA.objects.raw(f""" select created_datetime from device_sapa where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime + timedelta(microseconds=1)
                    if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                        sql_query_1= f'''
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
                        '''
                        sql_query_2 = '''
                        INSERT INTO device_sapa (created_datetime, device_id, pm10, pm25, humidity, temperature,so2,no2,o3,co)
                        values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        '''
                        params = [
                            last_data_before,
                            last_data_after,
                            name
                        ]

                        with connections['default'].cursor() as cursor:
                            cursor.execute(sql_query_1, params)
                            results= cursor.fetchall()

                            for row in results:
                                try:
                                    args= [
                                        row[0],
                                        row[1],
                                        row[2],
                                        row[3],
                                        row[4],
                                        row[5],
                                        row[6],
                                        row[7],
                                        row[8],
                                        row[9]
                                    ]
                                    cursor.execute(sql_query_2,args)
                                except jIntegrityError as e:
                                    continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveSAPA_raw(request)
                return HttpResponse("first row is inserted")
        else:
            saveSAPA_raw(request)
            saveTest_raw(request,"SAPA")
            return HttpResponse("row inserted successfully")
            
    else:
        return HttpResponseNotFound("wrong name")


def get_SATA_new(request):
    name = int(request.GET.get("name"))
    a=DeviceInfo.objects.filter(device="SATA")
    if name in list(a.values_list("device_id",flat=True)):
        if not a.get(device_id=name).is_test:
        
            if Device_SATA.objects.filter(device_id=name).last():
                last_data_before = Device_SATA.objects.raw(f""" select created_datetime from device_sata where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before>= timedelta(minutes=3):
                    saveSATA_raw(request)
                    last_data_after = Device_SATA.objects.raw(f""" select created_datetime from device_sata where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime + timedelta(microseconds=1)
                    if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                        sql_query_1= f'''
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
                        '''
                        sql_query_2 = '''
                        INSERT INTO device_sata (created_datetime, device_id, pm10, pm25, humidity, temperature,so2,no2,o3,co,spl,tvoc,pressure,windspeed,winddirection)
                        values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        '''
                        params = [
                            last_data_before,
                            last_data_after,
                            name
                        ]

                        with connections['default'].cursor() as cursor:
                            cursor.execute(sql_query_1, params)
                            results= cursor.fetchall()

                            for row in results:
                                try:
                                    args= [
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
                                        row[14]
                                    ]
                                    cursor.execute(sql_query_2,args)
                                except jIntegrityError as e:
                                    continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveSATA_raw(request)
                return HttpResponse("first row is inserted")
        else:
            saveSATA_raw(request)
            saveTest_raw(request,"SATA")
            return HttpResponse("row inserted successfully")
            
    else:
        return HttpResponseNotFound("wrong name")

def get_OSPL_new(request):
    name = int(request.GET.get("name"))
    a=DeviceInfo.objects.filter(device="OSPL")
    if name in list(a.values_list("device_id",flat=True)):
        if not a.get(device_id=name).is_test:
            if Device_OSPL.objects.filter(device_id=name).last():
                last_data_before = Device_OSPL.objects.raw(f""" select created_datetime from device_ospl where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before>= timedelta(minutes=3):
                    saveOSPL_raw(request)
                    last_data_after = Device_OSPL.objects.raw(f""" select created_datetime from device_ospl where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime + timedelta(microseconds=1)
                    if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                        sql_query_1= f'''
                        SELECT
                            time_bucket_gapfill(
                                '3 minutes', created_datetime) AS hourr,
                                device_id,
                                interpolate(avg(spl)),
                                interpolate(avg(pressure_amb)),
                                interpolate(avg(humidity)),
                                interpolate(avg(temperature))
                                from device_ospl
                        WHERE created_datetime between %s and %s and device_id= %s
                        group by hourr,device_id
                        '''
                        sql_query_2 = '''
                        INSERT INTO device_ospl (created_datetime, device_id, spl,pressure_amb, humidity, temperature)
                        values(%s,%s,%s,%s,%s,%s)
                        '''
                        params = [
                            last_data_before,
                            last_data_after,
                            name
                        ]

                        with connections['default'].cursor() as cursor:
                            cursor.execute(sql_query_1, params)
                            results= cursor.fetchall()

                            for row in results:
                                try:
                                    args= [
                                        row[0],
                                        row[1],
                                        row[2],
                                        row[3],
                                        row[4],
                                        row[5]
                                    ]
                                    cursor.execute(sql_query_2,args)
                                except jIntegrityError as e:
                                    continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveOSPL_raw(request)
                return HttpResponse("first row is inserted")
        else:
            saveOSPL_raw(request)
            return HttpResponse("row inserted successfully")
            
    else:
        return HttpResponseNotFound("wrong name")

def get_OPSGA(request):
    name = int(request.GET.get("name"))
    a=DeviceInfo.objects.filter(device="OPSGA")
    if name in list(a.values_list("device_id",flat=True)):
        if not a.get(device_id=name).is_test:
            if Device_OPSGA.objects.filter(device_id=name).last():
                last_data_before = Device_OPSGA.objects.raw(f""" select created_datetime from device_opsga where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime - timedelta(microseconds=1)
                if dtt.now() - last_data_before>= timedelta(minutes=3):
                    saveOPSGA_raw(request)
                    last_data_after = Device_OPSGA.objects.raw(f""" select created_datetime from device_opsga where device_id= {name} order by created_datetime desc limit 1 """)[0].created_datetime + timedelta(microseconds=1)
                    if  timedelta(minutes=3) < last_data_after - last_data_before <= timedelta(hours=4):
                        sql_query_1= f'''
                        SELECT
                            time_bucket_gapfill(
                                '3 minutes', created_datetime) AS hourr,
                                device_id,
                                interpolate(avg(no)),
                                interpolate(avg(no2)),
                                interpolate(avg(so2)),
                                interpolate(avg(co)),
                                interpolate(avg(flow)),
                                interpolate(avg(o2))
                                from device_opsga
                        WHERE created_datetime between %s and %s and device_id= %s
                        group by hourr,device_id
                        '''
                        sql_query_2 = '''
                        INSERT INTO device_opsga(created_datetime, device_id, no, no2, so2, co,flow,o2)
                        values(%s,%s,%s,%s,%s,%s,%s,%s)
                        '''
                        params = [
                            last_data_before,
                            last_data_after,
                            name
                        ]

                        with connections['default'].cursor() as cursor:
                            cursor.execute(sql_query_1, params)
                            results= cursor.fetchall()

                            for row in results:
                                try:
                                    args= [
                                        row[0],
                                        row[1],
                                        row[2],
                                        row[3],
                                        row[4],
                                        row[5],
                                        row[6],
                                        row[7],
                                    ]
                                    cursor.execute(sql_query_2,args)
                                except jIntegrityError as e:
                                    continue
                else:
                    return HttpResponseNotFound("less than 3 minutes")

                return HttpResponse("Done")
            else:
                saveOPSGA_raw(request)
                return HttpResponse("first row is inserted")
        else:
            saveOPSGA_raw(request)
            return HttpResponse("row inserted successfully")
            
    else:
        return HttpResponseNotFound("wrong name")
  

    
def get_KitHava(request):
    name = int(request.GET.get("name"))  # Default value 0 if "name" parameter is not present

    if name in range(133, 134) :
        Model = KitHava
        if Model.objects.last():
            if (
                dtt.now() - Model.objects.last().created_datetime
                >= timedelta(minutes=3)
            ):
                saveKit_hava(Model, request)
                saveKit_hava_raw(request)
                return HttpResponse("last object is available")
            else:
                return HttpResponse("less than 3 minutes")
                
        else:
            saveKit_hava(Model, request)
            saveKit_hava_raw(request)
            return HttpResponse("first row is inserted")
    else:
        return HttpResponseNotFound("wrong name")
        
def get_BNZN(request):
    if int(request.GET.get("name")) == 101:
         
        if BNZN_101.objects.last():
            if (
                dtt.now() - BNZN_101.objects.last().created_datetime
                >= timedelta(minutes=3)
            ):
                saveBNZN(BNZN_101, request)
                return HttpResponse("last object is available")
        else:
             saveBNZN(BNZN_101, request)
             return HttpResponse("first row is inserted")
    elif int(request.GET.get("name")) == 102:
         
        if BNZN_102.objects.last():
            if (
                dtt.now() - BNZN_102.objects.last().created_datetime
                >= timedelta(minutes=3)
            ):
                saveOSPL(BNZN_102, request)
                return HttpResponse("last object is available")
        else:
             saveOSPL(BNZN_102, request)
             return HttpResponse("first row is inserted")
    else:
        
        return HttpResponseNotFound("wrong name")
    
    
    
        