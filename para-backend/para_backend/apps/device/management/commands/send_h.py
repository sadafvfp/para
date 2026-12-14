import requests

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Send historical data to the OSPM batch API"

    def handle(self, *args, **options):
        data = {
            "device_id": 115,
            "total_batch": 2,
            "batch_id": 1,
            "data_h": [
                {
                    "created_datetime": "2026-12-08 03:00:00",
                    "pm10": 10,
                    "pm25": 12,
                    "temperature": 12,
                    "humidity": 12,
                    "flow": 12,
                    "error_code": 0,
                },
                {
                    "created_datetime": "2026-12-08 03:06:00",
                    "pm10": 10,
                    "pm25": 10,
                    "temperature": 10,
                    "humidity": 10,
                    "flow": 10,
                    "error_code": 0,
                },
                {
                    "created_datetime": "2026-12-08 03:09:00",
                    "pm10": 11,
                    "pm25": 11,
                    "temperature": 11,
                    "humidity": 11,
                    "flow": 11,
                    "error_code": 0,
                },
                {
                    "created_datetime": "2026-12-08 03:12:00",
                    "pm10": 13,
                    "pm25": 13,
                    "temperature": 13,
                    "humidity": 13,
                    "flow": 13,
                    "error_code": 0,
                },
            ],
            "data_s": [
                {
                    "created_datetime": "2026-12-08 03:03:00",
                    "pm10": 1,
                    "pm25": 1,
                    "temperature": 1,
                    "humidity": 1,
                    "flow": 1,
                    "error_code": 4,
                },
                {
                    "created_datetime": "2026-12-08 03:15:00",
                    "pm10": 2,
                    "pm25": 2,
                    "temperature": 2,
                    "humidity": 2,
                    "flow": 2,
                    "error_code": 4,
                },
            ],
        }

        resp = requests.post("http://5.182.44.115:18005/aqs/OSPM/batch/", json=data)

        # print(resp.status_code)
        with open("response.html", "w", encoding="utf-8") as file:
            file.write(resp.text)
        # print(resp.text)
