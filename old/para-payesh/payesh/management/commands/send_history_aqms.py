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
            # AQMSLog1.objects.create(
            #     aqms_id = send_data_log["stationId"],
            #     status = int(r1.status_code),
            #     response = r1.text if r1.status_code != 200 else None
            # )
            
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
                        
                    # AQMSLog2.objects.create(
                    #     aqms_id = send_data_log["stationId"],
                    #     status = int(r2.status_code),
                    #     response = resp ,
                    #     data = send_data_log
                    # )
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

    # def check_lst(self,device_id,start,end,device):
    #     count_query = ''
    #     count_query_sapa= """SELECT COUNT(*) FROM
    #                 hourly_average_sapa
    #             WHERE
    #                 hour BETWEEN %s AND %s AND device_id = %s

    #     """
    #     count_query_ospm= """SELECT COUNT(*) FROM
    #                 hourly_average_ospm
    #             WHERE
    #                 hour BETWEEN %s AND %s AND device_id = %s

    #     """
    #     count_query_esps= """SELECT COUNT(*) FROM
    #                 hourly_average_esps
    #             WHERE
    #                 hour BETWEEN %s AND %s AND device_id = %s

    #     """
    #     if device == "SAPA":
    #         count_query = count_query_sapa
    #     elif device == "OSPM":
    #         count_query = count_query_ospm
    #     elif device == "ESPS":
    #         count_query = count_query_esps

    #     id = DeviceInfo.objects.get(device = device,device_id=device_id).aqms_id
    #     try:
    #         track_aqms_before = TrackAQMS.objects.get(aqms_id=id)
    #     except TrackAQMS.DoesNotExist:
    #         print(f"TrackAQMS with aqms_id {id} does not exist")


    #     lst_before = track_aqms_before.lst
    #     if lst_before == None:
    #         track_aqms_before.lst = start
    #         track_aqms_before.save()
    #         print("lst is none",track_aqms_before.lst)


    #     track_aqms=TrackAQMS.objects.get(aqms_id=id)
    #     lst=track_aqms.lst
    #     if lst == start:
    #         try:
    #             with connections['default'].cursor() as cursor:
    #                     cursor.execute(count_query,[lst,end,device_id])
    #                     total_rows = cursor.fetchone()[0]
    #         except Exception as e :
    #             print(str(e))
    #         if total_rows:
    #             track_aqms.lst = end
    #             track_aqms.datetime = end
    #             track_aqms.save()
    #         print("lst is equal to start_time")

    #     elif timedelta(hours=0) <start - lst <= timedelta(hours=4):
    #         try:
    #             with connections['default'].cursor() as cursor:
    #                     cursor.execute(count_query,[lst,end,device_id])
    #                     total_rows = cursor.fetchone()[0]
    #                     print(total_rows,lst,end)
    #         except Exception as e :
    #             print(str(e))
    #         if total_rows:
    #             start = lst
    #             track_aqms.lst = end
    #             track_aqms.datetime = end
    #             track_aqms.save()

    #     elif start - lst > timedelta(hours=4):
    #         track_aqms.lst = end
    #         track_aqms.save()
    #         print("more than 4 hours")
    #     return start



    def data_collecting(self,device_id,start_time,end_time,device):
        raw_sql_query=" "
        sending_data_dict={ }
        # start_timee = self.check_lst(device_id,start_time,end_time,device)
        start_timee="2026-09-23 00:00:00"
        list_sending_data_dict = []
        raw_sql_query_sapa = """
        SELECT
            hour + interval '1 hour',
            device_id,
            pm10_avg,
            pm25_avg
        FROM
            hourly_average_sapa
        WHERE
            hour BETWEEN %s AND %s AND device_id = %s
        order by hour desc
        """
        raw_sql_query_ospm = """
        SELECT
            hour + interval '1 hour',
            device_id,
            pm10_avg,
            pm25_avg
        FROM
            hourly_average_ospm
        WHERE
            hour BETWEEN %s AND %s AND device_id = %s
        order by hour desc
        """
        raw_sql_query_esps = """
        SELECT
            hour + interval '1 hour',
            device_id,
            pm10_avg,
            pm25_avg
        FROM
            hourly_average_esps
        WHERE
            hour BETWEEN %s AND %s AND device_id = %s
        order by hour desc
        """
        
        if device == "SAPA":
            raw_sql_query = raw_sql_query_sapa
        elif device == "OSPM":
            raw_sql_query = raw_sql_query_ospm
        elif device == "ESPS":
            raw_sql_query = raw_sql_query_esps

        try:
            with connections['default'].cursor() as cursor:
                cursor.execute(raw_sql_query,[start_timee, end_time,device_id])
                results = cursor.fetchall()
                for result in results:


                    average_pm10 =  result[2]
                    average_pm25= result[3]
                    end_timee = result[0]
                    print(type(end_timee))
                    average_pm10 = average_pm10 if average_pm10 is not None else 0
                    average_pm25 = average_pm25 if average_pm25 is not None else 0
                    ok_pm25=100
                    ok_pm10=100
                    if average_pm10 == 0:
                        ok_pm10 = 0
                    if average_pm25 == 0:
                        ok_pm25 = 0
                    sending_data_dict = {
                        "PM10":round(float(average_pm10), 2),
                        "PM2_5":round(float(average_pm25), 2),
                        "PM10_Percent":ok_pm10,
                        "PM2_5_Percent":ok_pm25,
                        "Date": str(end_timee),
                    }
                    list_sending_data_dict.append(sending_data_dict)
        except Exception as e:
            print(str(e))
        return list_sending_data_dict


    def handle(self, *args, **kwargs):
        credentials ={
            1:{
                "payload":{'username': 'fanpaya','password':'fanp@yADo3pa3$','grant_type':'password'},
                "key":base64.b64decode("Qe98NlstCyP7AfmlWaNgjRNBkZrJ5Q9Z+SCBXpb9A6E="),
                "iv": base64.b64decode("vt2mS7YOuEhgLlQkaNo9IQ==")
            },
            2:{
                "payload":{'username': 'fanpaya2','password':'fan2p@yAFp@a$3','grant_type':'password'},
                "key":base64.b64decode("mzEcp+LOoyTAA0oa2Rz0BqC7362+YBEv51g7eBMb48c="),
                "iv": base64.b64decode("sBKXBGSsgmCUPntrLwHUJw==")
            }
            # 3:{
            #     "payload":{'username': 'fanpaya3','password':'fan3p@yAFp@a$3','grant_type':'password'},
            #     "key":base64.b64decode("rmXXMsv85amP2yXgkKg7FZSFn0nqmYA9fIcaBsTVH28="),
            #     "iv": base64.b64decode("L7y/VOTH1MytKN50ufiguw==")
            # },
            # 4:{
            #     "payload":{'username': 'Fanpaya4','password':'fan4p@yAFp@a$3','grant_type':'password'},
            #     "key":base64.b64decode("sWtz3d821YrNubR4FLplvj7P5S5wVUcOn8PJmBthw3E="),
            #     "iv": base64.b64decode("S8EylLliLnlslIXYSPMJOg==")
            # },
            # 5:{
            #     "payload":{'username': 'fanpaya5','password':'fan5p@yAFp@a$5','grant_type':'password'},
            #     "key":base64.b64decode("Iow8Yx1EV5lde50NrN9j2n1fdYSCYfaCIcDstzQS+AQ="),
            #     "iv": base64.b64decode("rXGVvlwwggJ8YY3mCnvwBg==")
            # },
            # 6:{
            #     "payload":{'username': 'fanpaya6','password':'fan6p@yAFp@a$3','grant_type':'password'},
            #     "key":base64.b64decode("tPQfKZTpZZa2Rhi7jI+WamnVE7uWFth0p6biGp7/fwY="),
            #     "iv": base64.b64decode("vuOr0cv/Ctt07qL2exHAhg==")
            # },
            # 7:{
            #     "payload":{'username': 'fanpaya7','password':'A$fan74040925','grant_type':'password'},
            #     "key":base64.b64decode("2Gh8GCKosMQT4TMB7zRIB8wnzS5bgVAyXytW+kK7/Hg="),
            #     "iv": base64.b64decode("pOx48s2B1RQRmR8WeqGCcw==")
            # },
            # 8:{
            #     "payload":{'username': 'fanpaya8','password':'Fanpaya8@#880','grant_type':'password'},
            #     "key":base64.b64decode("5Uo+aij1ubYE67i9rLuCmRTjHWgPWIxdakN4jjhPAMk="),
            #     "iv": base64.b64decode("ehmdqFx2WdUb+rrSlDYOZg==")
            # }
                
        }

        now = datetime.now()
        # old_start_time = now - timedelta(hours=1)
        start_time= datetime(2026, 9, 23, 0, 0)
        end_time = datetime(2026, 9, 26, 0, 0)
        list_data = list(DeviceInfo.objects.filter(is_aqms=True).values_list("device_id","aqms_id","device","aqms_credentails"))
        count = 0
        try:

            for i in list_data:
                if i[3] in [1,2] :
                    try:
                        print(i)
                        
                        # Ensure all necessary data is available
                        if not i[0] or not i[1] or not i[2] or not i[3]:
                            logger.warning(f"Skipping device due to missing data: {i}")
                            continue
                
                        sending_data_dict = self.data_collecting(i[0], start_time, end_time, i[2])
                        key = credentials[i[3]]["key"]
                        iv = credentials[i[3]]["iv"]
                
                        encrypted_data = self.encrypt_json_data(sending_data_dict, key, iv)
                        final_data_dict = {
                            "StationId": i[1],
                            "Data": encrypted_data
                        }
                        print(f"sending data dict: {sending_data_dict}")
                
                        j = json.dumps(final_data_dict)
                        loaded_r = json.loads(j)
                
                        print("**************************************")
                        send_data_log = {
                            "stationId": i[1],
                            "data": sending_data_dict,
                            "start_time": str(start_time),
                            "end_time": str(end_time)
                        }
                       
                        self.authenticate(credentials[i[3]], loaded_r, send_data_log)
                        count += 1
           
                    except Exception as ke:
                        logger.error(f"KeyError occurred for device {i}: {str(ke)}. Skipping this device.")
                        continue
           
        except Exception as e:
            print(str(e))
            logger.error('An error occurred during handle function: %s', str(e))
      
