from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
import json
from payesh.models import *
import requests
from datetime import datetime, timedelta
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
import base64
import logging
from django.db import connections
from requests.adapters import HTTPAdapter
logger = logging.getLogger('web')

class Command(BaseCommand):
    help = 'Calculate and send hourly averages for sensor data'

    def decrypt_json_data(self,encrypted_data,key,iv):

        encrypted_data_bytes = base64.b64decode(encrypted_data.encode('utf-8'))
        cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
        decryptor = cipher.decryptor()
        decrypted_padded_data = decryptor.update(encrypted_data_bytes) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        decrypted_data = unpadder.update(decrypted_padded_data) + unpadder.finalize()
        json_data = json.loads(decrypted_data.decode('utf-8'))
        return json_data

    def authenticate(self,payload1,payload2,send_data_log):
        s = requests.Session()
        s.mount('https://', HTTPAdapter(max_retries=10))

        try:
            r1 = s.post("https://aqms.doe.ir/Service/v1/login/", data=payload1["payload"] )
            AQMSLog1.objects.create(
                aqms_id = send_data_log["stationId"],
                status = int(r1.status_code),
                response = r1.text if r1.status_code != 200 else None
            )
            
            print(r1.text)
            print(f'request1 status {r1.status_code}')
            print("**************AUTHENTICATION PASSED ********")
            if r1.status_code == 200:
                auth_token = r1.json()['access_token']
                headers2 = {'content-type': 'application/x-www-form-urlencoded','authorization': f"Bearer {auth_token}"}
                try:
                    r2 = s.post("https://aqms.doe.ir/Service/api/v2/GasHourly/Insert", data=payload2, headers=headers2)
                    print(r2.text)
                    print(f'request2 status {r2.status_code}')
                    print("**************** DATA SENT**************************")
                    # log_data = {
                    #             "response1_status":r1.status_code,
                    #             "response_1_text":r1.text,
                    #             "response2_status":r2.status_code,
                    #             "response_2_text":r2.text,
                    # }
                    # logger.info(log_data)
                    if r2.status_code == 200:
                        r2_json = r2.json()
                        resp = self.decrypt_json_data(r2_json["data"],payload1["key"],payload1["iv"])
                        # log_aqms = {
                        #     "id": r2_json["stationId"],
                        #     "data":self.decrypt_json_data(r2_json["data"],payload1["key"],payload1["iv"])
                        # }
                        # logger2.info(log_aqms)
                    else:
                        if r2.status_code == 404 :
                            self.authenticate(payload1,payload2,send_data_log)
                        else :
                            resp = r2.text
                    # else:
                    #     print(f"{r2.status_code}, {r2.text}")
                        
                    AQMSLog2.objects.create(
                        aqms_id = send_data_log["stationId"],
                        status = int(r2.status_code),
                        response = resp ,
                        data = send_data_log
                    )
                except Exception as e:
                    print(str(e))
                    logger.error('An error occurred during API calls 2: %s', str(e))

            else:
                print("denied")
                # logger.error('request 1 status code not 200: r1_status %s , r1_response %s', r1.status_code,r1.text)

        except Exception as e:
            print(str(e))
            logger.error('An error occurred during API calls 1: %s', str(e))



    def encrypt_json_data(self,json_data, key, iv):

        json_bytes = json.dumps(json_data).encode('utf-8')
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(json_bytes) + padder.finalize()
        cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
        encryptor = cipher.encryptor()
        encrypted_data = encryptor.update(padded_data) + encryptor.finalize()
        return base64.b64encode(encrypted_data).decode('utf-8')

   


    
    def data_collecting(self,end_time, stationName):
        list_sending_data_dict = []
        devices_url = "https://back.shiraz.ir/sarv/devices/?device_type=air"
        token = "KetYoSUb.yxaZBcs2KHWSsQ8bX5e0olY442DNzeTE"
        headers = {"Authorization": f"Api-Key {token}"}
    
        s = requests.Session()
        s.mount("https://", HTTPAdapter(max_retries=10))
    
        # Get station list
        results = s.get(devices_url, headers=headers).json()["results"]
        # --------------------------
        # Find best matching station ID
        # --------------------------
        from difflib import SequenceMatcher
    
        def find_best_station_id(results, station_name):
            best_ratio = 0
            best_id = None
    
            for item in results:
                api_name = item.get("stationName", "")
                ratio = SequenceMatcher(None, station_name, api_name).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_id = item["id"]
            return best_id
    
        station_id = find_best_station_id(results, stationName)
    
        if not station_id:
            logger.error("No similar stationName found for: %s", stationName)
            return None
    
        api_url = f"https://back.shiraz.ir/sarv/air/{station_id}/?granularity=1"
        response = s.get(api_url, headers=headers)
    
        if response.status_code != 200:
            logger.error(
                "response status code and text from sarv %s %s",
                response.status_code,
                response.text,
            )
            return None
    
        data = response.json()
        if data['created_datetime'] != datetime.now().strftime("%Y-%m-%dT%H:00:00"):
            return None
    
        rename_map = {
            "pm10": "PM10",
            "pm25": "PM2_5"
        }
    
        sending_data_dict = {}
    
        for old_key, new_key in rename_map.items():
            raw_value = data.get(old_key)
    
            value = float(raw_value) if raw_value not in (None, "") else None
            sending_data_dict[new_key] = value
    
            percent_key = f"{new_key}_Percent"
            sending_data_dict[percent_key] = 100 if value is not None else 0
    
        sending_data_dict["Date"] = str(end_time)
    
        list_sending_data_dict.append(sending_data_dict)
    
        return list_sending_data_dict


    def handle(self, *args, **kwargs):
        credentials ={
                "payload":{'username': 'fanpaya3','password':'fan3p@yAFp@a$3','grant_type':'password'},
                "key":base64.b64decode("rmXXMsv85amP2yXgkKg7FZSFn0nqmYA9fIcaBsTVH28="),
                "iv": base64.b64decode("L7y/VOTH1MytKN50ufiguw==")
        }

        now = datetime.now()
        old_start_time = now - timedelta(hours=1)
        start_time= datetime(old_start_time.year, old_start_time.month, old_start_time.day, old_start_time.hour, 0)
        end_time = datetime(now.year, now.month, now.day, now.hour, 0)
        list_data = list(DeviceInfo.objects.filter(device_id__in = [117,118,119,120,121,122,123,133],device = "SAPA").values_list("aqms_id","stationName"))
        count = 0
        try:

            for i in list_data:
                # if i[3]==6 :
                    try:
                        print(i)
                        
                        # Ensure all necessary data is available
                        if not i[0] or not i[1] :
                            logger.warning(f"Skipping device due to missing data: {i}")
                            continue
                
                        sending_data_dict = self.data_collecting(end_time, i[1])
                        if sending_data_dict is None:
                            logger.error(f"station {i[1]}({i[0]}) is out dated")
                            continue
                        key = credentials["key"]
                        iv = credentials["iv"]
                
                        encrypted_data = self.encrypt_json_data(sending_data_dict, key, iv)
                        final_data_dict = {
                            "StationId": i[0],
                            "Data": encrypted_data
                        }
                        print(f"sending data dict: {sending_data_dict}")
                
                        j = json.dumps(final_data_dict)
                        loaded_r = json.loads(j)
                
                        print("**************************************")
                        send_data_log = {
                            "stationId": i[0],
                            "data": sending_data_dict,
                            "start_time": str(start_time),
                            "end_time": str(end_time)
                        }
                       
                        self.authenticate(credentials, loaded_r, send_data_log)
                        count += 1
           
                    except Exception as ke:
                        logger.error(f"KeyError occurred for device {i}: {str(ke)}. Skipping this device.")
                        continue
           
        except Exception as e:
            print(str(e))
            logger.error('An error occurred during handle function: %s', str(e))
      
