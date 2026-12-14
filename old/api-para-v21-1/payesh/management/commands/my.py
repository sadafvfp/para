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
    # def authenticate(self,jsonn):
    #     payload1 = { 'username': 'fanpaya','password':'fanp@yADo3pa3$','grant_type':'password'}
    #     try:
    #         payload1 = { 'username': 'fanpaya','password':'fanp@yADo3pa3$','grant_type':'password'}
    #         r1 = requests.post("https://aqms.doe.ir/Service/v1/login/", data=payload1 )
    #         print(r1.text)
    #         print(f'request1 status {r1.status_code}')
    #         print("**************AUTHENTICATION PASSED ********")
    #         if r1.status_code == 200:
    #             auth_token = r1.json()['access_token']
    #             headers2 = {'content-type': 'application/x-www-form-urlencoded','authorization': f"Bearer {auth_token}"}
    #             payload2 = jsonn
    #             try:
    #                 r2=requests.post("https://aqms.doe.ir/Service/api/v2/GasHourly/Insert", data=payload2,headers=headers2 )
    #                 print(r2.text)
    #                 print(f'request2 status {r2.status_code}')
    #                 print("**************** DATA SENT**************************")
    #                 log_data = {
    #                             "response1_status":r1.status_code,
    #                             "response2_status":r2.status_code,
    #                 }
    #                 j = json.dumps(log_data)
    #                 logging.info(json.loads(j))
    #                 if r2.status_code == 404 :
    #                     self.authenticate(payload2)
    #                 else:
    #                     print("done") 
    #             except Exception as e:
    #                 print("Site not rechable r2")
    #                 logging.error('An error occurred during API calls: %s', str(e))
             
    #         else:
    #             print("denied")
        
    #     except requests.exceptions.ConnectionError:
    #         print("Site not rechable r1")
            
       
        
    # def encrypt_json_data(self,json_data, key, iv):
    #     # Serialize JSON data to bytes
    #     json_bytes = json.dumps(json_data).encode('utf-8')
    
    #     # Create a padding scheme
    #     padder = padding.PKCS7(128).padder()
    
    #     # Pad the JSON data to match the block size (128 bits)
    #     padded_data = padder.update(json_bytes) + padder.finalize()
    
    #     # Create a cipher object
    #     cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    
    #     # Create an encryptor
    #     encryptor = cipher.encryptor()
    
    #     # Encrypt the padded JSON data
    #     encrypted_data = encryptor.update(padded_data) + encryptor.finalize()
    
    #     return base64.b64encode(encrypted_data).decode('utf-8')
        
    # def data_collecting(self,data,start_time,end_time,device,stationId):
    #     if device == "SAPA":
    #         average_co = data.aggregate(Avg('co'))["co__avg"]
    #         average_no2 = data.aggregate(Avg('no2'))["no2__avg"]
    #         average_so2 = data.aggregate(Avg('so2'))["so2__avg"]
    #         average_o3 = data.aggregate(Avg('o3'))["o3__avg"]
    #         average_pm10 = data.aggregate(Avg('pm10'))["pm10__avg"]
    #         average_pm25=data.aggregate(Avg('pm25'))["pm25__avg"]
    #         average_co = average_co if average_co is not None else 0
    #         average_no2 = average_no2 if average_no2 is not None else 0
    #         average_so2 = average_so2 if average_so2 is not None else 0
    #         average_o3 = average_o3 if average_o3 is not None else 0
    #         average_pm10 = average_pm10 if average_pm10 is not None else 0
    #         average_pm25 = average_pm25 if average_pm25 is not None else 0
    #         ok_pm25=0
    #         ok_pm10=0
    #         ok_so2=0
    #         ok_no2=0
    #         ok_o3=0
    #         ok_co=0
    #         for i in data:
    #             if 0 <i.pm25:
    #                 ok_pm25+=1
    #         for i in data:
    #             if 0< i.pm10: 
    #                 ok_pm10+=1
    #         for i in data:
    #             if 0< i.co : 
    #                 ok_co+=1
    #         for i in data:
    #             if 0< i.o3: 
    #                 ok_o3+=1
    #         for i in data:
    #             if 0< i.no2 : 
    #                 ok_no2+=1
    #         for i in data:
    #             if 0< i.so2 : 
    #                 ok_so2+=1
    #         number=data.count()
    #         if number == 0:
    #             number =1
            
    #         pm25_percent = int(ok_pm25/number*100)
    #         pm10_percent = int(ok_pm10/number*100)
    #         so2_percent = int(ok_so2/number*100)
    #         no2_percent = int(ok_no2/number*100)
    #         o3_percent = int(ok_o3/number*100)
    #         co_percent = int(ok_co/number*100)
    #     elif device == "OSPM":

    #         average_pm10 = data.aggregate(Avg('pm10'))["pm10__avg"]
    #         average_pm25=data.aggregate(Avg('pm25'))["pm25__avg"]
    #         average_pm10 = average_pm10 if average_pm10 is not None else 0
    #         average_pm25 = average_pm25 if average_pm25 is not None else 0
    #         ok_pm25=0
    #         ok_pm10=0
    #         for i in data:
    #             if 0< i.pm25 :
    #                 ok_pm25+=1
    #         for i in data:
    #             if 0< i.pm10 : 
    #                 ok_pm10+=1
    #         number=data.count()
    #         if number == 0:
    #             number =1
            
    #         pm25_percent = int(ok_pm25/number*100)
    #         pm10_percent = int(ok_pm10/number*100)
            
        
    #     print(f"start:{start_time} ,  end:{end_time}")
    #     if device == "OSPM":
    #         sending_data_dict = {
    #             "PM10":round(average_pm10, 2),
    #             "PM2_5":round(average_pm25, 2),
    #             "PM10_Percent":pm10_percent,
    #             "PM2_5_Percent":pm25_percent,
    #             "Date": str(end_time),}
    #         send_data_log= {
    #             "stationId":stationId,
    #             "data" :  sending_data_dict,
    #             "start_time":str(start_time),
    #             "end_time":str(end_time)
    #         }
    #     elif device == "SAPA":
    #         sending_data_dict = {
    #             "PM10":round(average_pm10, 2),
    #             "PM2_5":round(average_pm25, 2),
    #             "CO":round(average_co, 2),
    #             "NO2":round(average_no2, 2),
    #             "O3":round(average_o3, 2),
    #             "SO2":round(average_so2, 2),
    #             "PM10_Percent":pm10_percent,
    #             "PM2_5_Percent":pm25_percent,
    #             "O3_Percent":o3_percent,
    #             "NO2_Percent":no2_percent,
    #             "SO2_Percent":so2_percent,
    #             "CO_Percent":co_percent,
    #             "Date": str(end_time),}
    #         send_data_log= {
    #             "stationId":stationId,
    #             "data" :  sending_data_dict,
    #             "start_time":str(start_time),
    #             "end_time":str(end_time)
    #         }

    #     a= json.dumps(send_data_log)
    #     logging.info(json.loads(a))
    #     list_sending_data_dict = [sending_data_dict]
        
    #     return list_sending_data_dict


    def handle(self, *args, **kwargs):
        start= datetime.now()
        print(f'start time {start}')
        raw_sql_query_1 = f"""
            select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id,so2, no2,o3,co,pm10,pm25,temperature,humidity from device_sapa where device_id = %s order by created_datetime desc limit 1
        """
        raw_sql_query_2 = f"""
            select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id ,pm10,pm25,temperature,humidity from device_ospm where device_id = %s order by created_datetime desc limit 1
        """
        raw_sql_query_3= f"""
            select time_bucket('3 minutes', created_datetime) AS ccreated_datetime,device_id ,pm10,pm25,pressure,temperature,humidity from device_esps where device_id = %s order by created_datetime desc limit 1
        """
        raw_sql_query_4= f"""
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
            end= datetime.now()
            print(f'start time {end}')
            print(f'duration {end-start}')
        except Exception as e:
            print(str(e))
        # Calculate the time window for the previous hour
        # log_file_path = 'api_log.json'
        # logging.basicConfig(filename=log_file_path, level=logging.INFO,format='%(asctime)s - %(levelname)s - %(message)s' )
        # key_base64 = "Qe98NlstCyP7AfmlWaNgjRNBkZrJ5Q9Z+SCBXpb9A6E="
        # iv_base64 =  "vt2mS7YOuEhgLlQkaNo9IQ=="
        
        # key = base64.b64decode(key_base64)
        # iv = base64.b64decode(iv_base64)
        # now = datetime.now()
        # old_start_time = now - timedelta(hours=1)
        # start_time= datetime(old_start_time.year, old_start_time.month, old_start_time.day, old_start_time.hour, 0)
        # end_time = datetime(now.year, now.month, now.day, now.hour, 0)
        # data1 = OSPM_134.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data2 = OSPM_135.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data3 = OSPM_136.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)

        # data4 = SAPA_131.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        
        # data5 = OSPM_118.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data6 = OSPM_142.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data7 = OSPM_126.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data8 = OSPM_133.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data9 = OSPM_117.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data10 = OSPM_116.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data11 = OSPM_115.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data12 = OSPM_132.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        # data13 = SAPA_132.objects.filter(created_datetime__gte=start_time, created_datetime__lt=end_time)
        
        
        # # (data5,399,"OSPM"),
        # list_data = [(data1,404,"OSPM"),(data2,403,"OSPM"),(data3,402,"OSPM"),(data4,412,"SAPA"),(data6,140,"OSPM"),(data7,422,"OSPM"),(data8,414,"OSPM"),(data9,415,"OSPM"),(data10,425,"OSPM"),(data11,426,"OSPM"), (data12,423,"OSPM"),(data13,413,"SAPA"),(data5,399,"OSPM"),]
        
        # for i in list_data:
        #   sending_data_dict = self.data_collecting(i[0],start_time,end_time,i[2],i[1])
        #   encrypted_data = self.encrypt_json_data(sending_data_dict,key,iv)
        #   final_data_dict = {
        #     "StationId":i[1],
        #     "Data":encrypted_data
        #     }
        #   print(final_data_dict)
        #   j = json.dumps(final_data_dict)
        #   loaded_r = json.loads(j)
        # #   self.authenticate(loaded_r)
    
        
            

 