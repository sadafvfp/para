from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
import json
from django.db.models import Avg
from psycopg2 import IntegrityError
# from payesh.models import OSPM_134 , SAPA_110
from django.http import HttpResponse, HttpResponseNotFound
import requests
from datetime import datetime, timedelta
from django.db.models import Avg
from django.db import connections, OperationalError
from django.db.utils import IntegrityError as jIntegrityError
import jdatetime
import time
class Command(BaseCommand):
    help = 'Calculate and send hourly averages for sensor data'
    def get_fresh_session(self):
        s = requests.Session()
        # Use headers similar to a browser to avoid bot-blocking
        s.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Referer": "https://aqms.doe.ir/",
        })
        # GET the homepage (or any page that sets session cookie)
        r = s.get("https://aqms.doe.ir/")
        r.raise_for_status()
        # Now the session should contain ASP.NET_SessionId
        sess_id = s.cookies.get("ASP.NET_SessionId")
        return sess_id

    def insert(self,table,granularity):
        end_date =jdatetime.datetime.now()
        start_date = jdatetime.datetime.now() - timedelta(days=2)
        # start_date = jdatetime.datetime(1404,5,2,0,0,0)
        # end_date =jdatetime.datetime(1404,7,7,0,0,0)
        count =0
        session_id = self.get_fresh_session()
        headers = {
            "Cookie": f"AspxAutoDetectCookieSupport=1; ASP.NET_SessionId={session_id};"
        }
        while start_date <= end_date:
            data = {
                "Date" : start_date.strftime("%Y/%m/%d %H:00"),
                "type" :granularity,
            }
            post_aqms = requests.post('https://aqms.doe.ir/Home/GetAQIData/',data=data,headers=headers)
            data_json = post_aqms.json()["Data"]

            raw_sql_query_2=f"""
            INSERT INTO {table} (created_datetime,co,o3,no2, so2,pm10,pm25,aqi,pollutant,statename,regionname,stationname)
                VALUES (%s, %s, %s, %s, %s, %s,%s, %s, %s, %s, %s, %s)
                ON CONFLICT (created_datetime)
                DO UPDATE SET
                    co = EXCLUDED.co,
                    o3 = EXCLUDED.o3,
                    no2 = EXCLUDED.no2,
                    so2 = EXCLUDED.so2,
                    pm10 = EXCLUDED.pm10,
                    pm25 = EXCLUDED.pm25,
                    aqi = EXCLUDED.aqi,
                    pollutant = EXCLUDED.pollutant,
                    statename = EXCLUDED.statename,
                    regionname = EXCLUDED.regionname,
                    stationname = EXCLUDED.stationname
            """

            for i in data_json:

                    try:

                        params = [
                                    jdatetime.datetime.strptime(i["Date_Shamsi"], '%Y/%m/%d %H:%M:%S').togregorian() if i["Date_Shamsi"] else None,
                                    float(i["CO"]) if i["CO"] else None,
                                    float(i["O3"]) if i["O3"]  else None,
                                    float(i["NO2"]) if i["NO2"]  else None,
                                    float(i["SO2"]) if i["SO2"]  else None,
                                    float(i["PM10"]) if i["PM10"]  else None,
                                    float(i["PM2_5"]) if i["PM2_5"]  else None,
                                    float(i["AQI"]) if i["AQI"]  else None,
                                    i["Pollutant"] if i["Pollutant"]  else None,
                                    i["StateName_Fa"] if i["StateName_Fa"]  else None,
                                    i["Region_Fa"] if i["Region_Fa"]  else None,
                                    i["StationName_Fa"] if i["StationName_Fa"]  else None,
                        ]
                        with connections['default'].cursor() as cursor:

                            try:
                                cursor.execute(raw_sql_query_2, params)
                                print(params)
                            except Exception as e:
                                print(e)
                                # If duplicate key, skip this row and continue with the next
                                continue
                            print(count)
                            count+=1

                    except Exception as e:
                            print({'error': str(e)})

            start_date += timedelta(hours=1)
            print(f"--------------------------------------------------------- {start_date} ----------------------------------------------------------")




    def handle(self, *args, **kwargs):
        self.insert('device_aqms_24',1)
        print("######################## 24 ########################")
        time.sleep(1)
        self.insert('device_aqms_12',2)
        print("######################## 12 ########################")



