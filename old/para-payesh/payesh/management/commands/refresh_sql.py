from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
from paraPayesh.AQICalculator import AQICalculator
from django.db import connections, OperationalError
from time import sleep

class Command(BaseCommand):
    help = 'Calculate and send hourly averages for sensor data'
    
    def handle(self, *args, **kwargs):
        # Calculate the time window for the previous hour
        
        now = datetime.now()
        old_start_time = now - timedelta(days=3)
        start_time= datetime(old_start_time.year, old_start_time.month, old_start_time.day, old_start_time.hour, 0)
        end_time = datetime(now.year, now.month, now.day, now.hour, 0)
    
        start_date_str = start_time.strftime('%Y-%m-%d %H:%M:%S')
        end_date_str = end_time.strftime('%Y-%m-%d %H:%M:%S')
        hourly = ['hourly_average_ospm','hourly_average_esps','hourly_average_sata','hourly_average_ospl','hourly_average_kit','hourly_average_opsga',]
        raw_sql_query = """
        CALL refresh_continuous_aggregate(%s, %s , %s);
        """
        

        for i in hourly:
            params=[
                i,
                start_date_str,
                end_date_str
            ]

            try:
                with connections['default'].cursor() as cursor:
                    cursor.execute(raw_sql_query,params)
                
                
            except OperationalError as e:
                print({'error': str(e)})
            sleep(1)
            print(params)
            print("**************************")
    
        
            

 