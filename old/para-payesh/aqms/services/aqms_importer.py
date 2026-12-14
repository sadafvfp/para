import requests

from django.db import transaction

from aqms.models import AQMSStation, Measurement24h, Measurement12h

from jdatetime import datetime as jdatetime


class AQMSImporter:
    def __init__(self, granularity, hour):
        self.granularity = granularity
        self.hour = hour
        self.session = requests.Session()

    BASE_URL = "https://aqms.doe.ir"

    def fetch_data(self):

        self.session.get(
            self.BASE_URL,
            timeout=30,
        )
        data = {
            "Date": self.hour.strftime("%Y/%m/%d %H:00"),
            "type": self.granularity,
        }
        response = self.session.post(
            f"{self.BASE_URL}/Home/GetAQIData/",
            data=data,
            timeout=30,
        )

        response.raise_for_status()

        return response.json()["Data"]

    @staticmethod
    def make_station_key(
        station_name,
        state_name,
    ):
        return f"{state_name}|{station_name}"

    @staticmethod
    def parse_datetime(shamsi_datetime):
        """
        1405/04/01 11:00:00
        """

        jdt = jdatetime.strptime(
            shamsi_datetime,
            "%Y/%m/%d %H:%M:%S",
        )

        return jdt.togregorian()

    def run(self):
        rows = self.fetch_data()
        print(rows)

        # ---------------------------------------------------
        # Load stations once
        # ---------------------------------------------------
        with transaction.atomic():
            station_map = {
                f"{s.state_name}|{s.station_name}": s.id
                for s in AQMSStation.objects.only(
                    "id",
                    "station_name",
                    "state_name",
                )
            }
            print(station_map)

            # ---------------------------------------------------
            # Collect missing stations
            # ---------------------------------------------------

            missing_stations = {}

            for row in rows:

                key = self.make_station_key(
                    row["StationName_Fa"],
                    row["StateName_Fa"],
                )

                if key not in station_map:
                    missing_stations[key] = AQMSStation(
                        station_name=row["StationName_Fa"],
                        state_name=row["StateName_Fa"],
                        station_name_en=row["StationName_En"],
                        state_name_en=row["StateName_En"],
                    )

            if missing_stations:

                AQMSStation.objects.bulk_create(
                    missing_stations.values(),
                    ignore_conflicts=True,
                )

                new_stations = AQMSStation.objects.filter(
                    station_name__in=[s.station_name for s in missing_stations.values()]
                )

                for s in new_stations:
                    station_map[f"{s.state_name}|{s.station_name}"] = s.id
                print(station_map)

            # ---------------------------------------------------
            # Build measurements
            # ---------------------------------------------------

            measurements = []
            model = Measurement12h if self.granularity == 2 else Measurement24h
            for row in rows:

                key = self.make_station_key(
                    row["StationName_Fa"],
                    row["StateName_Fa"],
                )

                station_id = station_map[key]

                measurements.append(
                    model(
                        created_datetime=self.hour.togregorian(),
                        station_id=station_id,
                        pm10_aqi=row["PM10"],
                        pm25_aqi=row["PM2_5"],
                        so2_aqi=row["SO2"],
                        no2_aqi=row["NO2"],
                        o3_aqi=row["O3"],
                        co_aqi=row["CO"],
                        aqi = row["AQI"],
                        pollutant = row["Pollutant"]
                    )
                )

            # ---------------------------------------------------
            # Bulk insert
            # ---------------------------------------------------

            model.objects.bulk_create(
                measurements,
                batch_size=1000,
                ignore_conflicts=True,
            )

            return len(measurements)
