from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
from django.db import connections, OperationalError
from time import sleep

class Command(BaseCommand):
    help = 'Calculate and send hourly averages for sensor data'

    def handle(self, *args, **kwargs):
        raw_sql_query1 = """
        REFRESH MATERIALIZED VIEW public.device_ospm24_mv;

        INSERT INTO public.device_ospm24 (device_id, created_datetime, pm10, pm25)
        SELECT device_id, created_datetime, pm10, pm25
        FROM public.device_ospm24_mv
        ON CONFLICT (device_id, created_datetime)
        DO UPDATE SET
            pm10 = EXCLUDED.pm10,
            pm25 = EXCLUDED.pm25;
        """
        raw_sql_query2 ="""
        REFRESH MATERIALIZED VIEW public.device_esps24_mv;

        INSERT INTO public.device_esps24 (device_id, created_datetime, pm10, pm25)
        SELECT device_id, created_datetime, pm10, pm25
        FROM public.device_esps24_mv
        ON CONFLICT (device_id, created_datetime)
        DO UPDATE SET
            pm10 = EXCLUDED.pm10,
            pm25 = EXCLUDED.pm25;
        """
        raw_sql_query3 ="""
        REFRESH MATERIALIZED VIEW public.device_sapa24_mv;

        INSERT INTO public.device_sapa24 (device_id, created_datetime, pm10, pm25,so2,no2,o3,co)
        SELECT device_id, created_datetime, pm10, pm25,so2,no2,o3,co
        FROM public.device_sapa24_mv
        ON CONFLICT (device_id, created_datetime)
        DO UPDATE SET
            pm10 = EXCLUDED.pm10,
            pm25 = EXCLUDED.pm25,
            so2 = EXCLUDED.so2,
            no2 = EXCLUDED.no2,
            o3 = EXCLUDED.o3,
            co = EXCLUDED.co;
        """

        raw_sql_query4 ="""
        REFRESH MATERIALIZED VIEW public.device_ospm12_mv;

        INSERT INTO public.device_ospm12 (device_id, created_datetime, pm10, pm25)
        SELECT device_id, created_datetime, pm10, pm25
        FROM public.device_ospm12_mv
        ON CONFLICT (device_id, created_datetime)
        DO UPDATE SET
            pm10 = EXCLUDED.pm10,
            pm25 = EXCLUDED.pm25;
        """
        raw_sql_query5 ="""
        REFRESH MATERIALIZED VIEW public.device_esps12_mv;

        INSERT INTO public.device_esps12 (device_id, created_datetime, pm10, pm25)
        SELECT device_id, created_datetime, pm10, pm25
        FROM public.device_esps12_mv
        ON CONFLICT (device_id, created_datetime)
        DO UPDATE SET
            pm10 = EXCLUDED.pm10,
            pm25 = EXCLUDED.pm25;
        """
        raw_sql_query6 ="""
        REFRESH MATERIALIZED VIEW public.device_sapa12_mv_particle;
        REFRESH MATERIALIZED VIEW public.device_sapa12_mv_gas1;
        REFRESH MATERIALIZED VIEW public.device_sapa12_mv_gas2;

        INSERT INTO public.device_sapa12 (device_id, created_datetime, pm10, pm25, so2, no2, o3, co)
        SELECT
            p.device_id,
            p.created_datetime,
            p.pm10,
            p.pm25,
            g1.so2,
            g1.no2,
            g2.o3,
            g2.co
        FROM device_sapa12_mv_particle AS p
        JOIN device_sapa12_mv_gas1 AS g1
            ON p.created_datetime = g1.created_datetime AND p.device_id = g1.device_id
        JOIN device_sapa12_mv_gas2 AS g2
            ON p.created_datetime = g2.created_datetime AND p.device_id = g2.device_id
        ORDER BY p.device_id DESC, p.created_datetime DESC
        ON CONFLICT (device_id, created_datetime)
        DO UPDATE SET
            pm10 = EXCLUDED.pm10,
            pm25 = EXCLUDED.pm25,
            so2 = EXCLUDED.so2,
            no2 = EXCLUDED.no2,
            o3 = EXCLUDED.o3,
            co = EXCLUDED.co;

        """
        list_sql = [raw_sql_query1,raw_sql_query2,raw_sql_query3,raw_sql_query4,raw_sql_query5,raw_sql_query6]





        try:
            with connections['default'].cursor() as cursor:
                for i in list_sql:
                    cursor.execute(i)
                    sleep(1)


        except OperationalError as e:
            print({'error': str(e)})
        print("**************************")




