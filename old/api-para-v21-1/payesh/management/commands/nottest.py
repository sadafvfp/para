from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
import json
from django.db.models import Avg 
from payesh.models import *
from django.http import HttpResponse, HttpResponseNotFound
import requests
from datetime import datetime, timedelta
from django.db.models import Avg 
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
import base64
import time
from requests.adapters import HTTPAdapter, Retry
import logging
import time
from api.serializers import *



class Command(BaseCommand):
    help = 'Calculate and send hourly averages for sensor data'
 
    def handle(self, *args, **kwargs):
        start= datetime.now()
        print(f'start time {start}')
        raw_sql_query_1 = f"""
            select distinct on (device_id) time_bucket('3 minutes', created_datetime) AS ccreated_datetime,* from device_sapa where created_datetime between %s and %s and device_id in %s order by device_id desc 
        """
        raw_sql_query_2 = f"""
            select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id ,pm10,pm25,temperature,humidity from device_ospm where created_datetime between %s and %s order by device_id desc 
        """
        raw_sql_query_3= f"""
            select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id ,pm10,pm25,pressure,temperature,humidity from device_esps where created_datetime between %s and %s order by device_id desc
        """
        raw_sql_query_4= f"""
            select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id,so2,no2,o3,co,pm10,pm25,pressure,temperature,humidity,tvoc, spl,winddirection,windspeed from device_sata where created_datetime between %s and %s order by device_id desc
        """
        list_sapa =[] 
        list_ospm = []
        list_esps = []
        list_sata = []
        a= datetime.now() - timedelta(minutes=3)
       
        
        sapa_list=list(DeviceInfo.objects.filter(device="SAPA",is_test=False).values_list("device_id",flat=True))
#     try:
        b=Device_SAPA_Abstract.objects.raw(raw_sql_query_1,[a,datetime.now(),tuple(sapa_list)])
        # list_sapa.append(a)

        
    # except Exception as e:
    #     continue


        ospm_list=list(DeviceInfo.objects.filter(device="OSPM",is_test=False).values_list("device_id",flat=True))
#     try:
        c=Device_OSPM_Abstract.objects.raw(raw_sql_query_2,[a,datetime.now(),tuple(ospm_list)])
        # list_ospm.append(a)

    # except Exception:
    #     continue


        esps_list=list(DeviceInfo.objects.filter(device="ESPS",is_test=False).values_list("device_id",flat=True))
#     try:
        d=Device_ESPS_Abstract.objects.raw(raw_sql_query_3,[a,datetime.now(),tuple(esps_list)])
        # list_esps.append(a)

    # except Exception as e:
    #     continue
    
        sata_list=list(DeviceInfo.objects.filter(device="SATA",is_test=False).values_list("device_id",flat=True))
#     try:
        e=Device_SATA_Abstract.objects.raw(raw_sql_query_4,[a,datetime.now(),tuple(sata_list)])
        # list_sata.append(a)
 
        
    # except Exception as e:
    #     continue


        serialized_sapa= SAPAserializer_new(b,many=True)
        serialized_ospm= OSPMserializer_new(c,many=True)
        serialized_esps= ESPSserializer_new(d,many=True)
        serialized_sata= SATAserializer_new(e,many=True)
        end= datetime.now()
        print(f'start time {end}')
        print(f'duration {end-start}')
        print({
            'sapa': serialized_sapa.data,
            'ospm': serialized_ospm.data,
            'esps': serialized_esps.data,
            'sata':serialized_sata.data
        })

   
            

 