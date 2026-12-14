from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
import json
from payesh.models import *
import chardet

class Command(BaseCommand):
    help = 'Calculate and send hourly averages for sensor data'


    def detect_encoding(self,file_path):
        with open(file_path, 'rb') as file:
            result = chardet.detect(file.read())
            return result['encoding']
    def filter_json(self,input_path, output_path):
        with open(input_path, 'r', encoding='utf-8') as json_file:
            data = json.load(json_file)

            # Loop through each element and remove unwanted keys
            for key, values in data.items():
                for item in values:
                    # Remove unwanted keys
                    unwanted_keys = ["SO2AQI",
                                     "NO2AQI",
                                     "COAQI",
                                     "O3AQI",
                                     "PM25AQI",
                                     "PM10AQI",
                                     "AQI",
                                     "display_datetime",
                                     "pm10",
                                     "pm25",
                                     "so2",
                                     "co",
                                     "no2",
                                     "o3",
                                     "pressure",
                                     "humidity",
                                     "temperature",
                                     "routeUrl",
                                     "mainPollutant",
                                     "created_datetime",
                                     "device",


                    ]
                    for key_to_remove in unwanted_keys:
                        item.pop(key_to_remove, None)

        # Save the modified data to a new JSON file
        with open(output_path, 'w', encoding='utf-8') as output_file:
            json.dump(data, output_file, ensure_ascii=False, indent=2)

    def handle(self, *args, **kwargs):
    #   self.filter_json('information.json', 'filtered_information.json')
        with open('filtered_information.json', 'r', encoding='utf-8') as json_file:
            data = json.load(json_file)

            # Loop through each element and remove unwanted keys
            for key, values in data.items():
                for i in values:
                    print(key)
                    sapa = DeviceInfo(
                            device=key,
                            device_id=i['idStation'],
                            latitude=i['latitude'],
                            longitude=i['longitude'],
                            province=i['province'],
                            city=i['city'],
                            is_test=False,
                            stationName=i['stationName'],
                            slug=slugify(i['stationName'] +" " + "شهر"+ " " + i['city'],allow_unicode=True)
                        )
                    sapa.save()
                # for item in values:
                #     sapa = DeviceInfo(
                #         device=key,
                #         device_id=values[item]['idStation'],
                #         latitude=values[item]['latitude'],
                #         longitude=values[item]['longitude'],
                #         province=item['province'],
                #         city=item['city'],
                #         station_name=item['stationName'],
                #     )
                #     sapa.save()



        # detected_encoding = self.detect_encoding('information.json')
        # with open('information.json', 'r',encoding=detected_encoding) as json_file:
        #  json_data = json.load(json_file)
        #  j=0


        # selected_data = []

        # for stations in json_data.values():
        #     for station in stations:
        #         selected_info = {
        #             "idStation": station["idStation"],
        #             "province": station["province"],
        #             "city": station["city"],
        #             "device": station["device"],
        #             "stationName": station["stationName"],
        #             "latitude": station["latitude"],  # Check if latitude exists
        #             "longitude": station["longitude"],  # Check if longitude exists
        #         }
        #         selected_data.append(selected_info)
        # with open('selected_data.json', 'w') as output_file:
        #     json.dump(selected_data, output_file, indent=2)

# Print or use the selected_data as needed




            # sensor_data = Devices(
            #     pm25=float(i['pm25']),
            #     so2=float(i['so2']),
            #     no2=float(i['no2']),
            #     co=float(i['co']),
            #     o3=float(i['o3']),
            #     pm10=float(i['pm10']),
            #     humidity = float(i['humidity']),
            #     temperature =float(i['temperature']),
            #     device_id = 106,
            #     created_datetime=datetime.strptime(f"{i['created_datetime']}", '%Y-%m-%d %H:%M:%S.%f'),

            # )
            # sensor_data.save()




