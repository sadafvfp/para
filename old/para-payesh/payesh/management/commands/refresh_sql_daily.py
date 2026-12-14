from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
from paraPayesh.AQICalculator import AQICalculator
from django.db import connections, OperationalError
from time import sleep

class Command(BaseCommand):
    help = 'Calculate daily average'
    
    def handle(self, *args, **kwargs):
        # Calculate the time window for the previous hour
        
        now = datetime.now()
        old_start_time = now - timedelta(days=5)
        start_time= datetime(old_start_time.year, old_start_time.month, old_start_time.day, old_start_time.hour, 0)
        end_time = datetime(now.year, now.month, now.day, now.hour, 0)
    
        start_date_str = start_time.strftime('%Y-%m-%d %H:%M:%S')
        end_date_str = end_time.strftime('%Y-%m-%d %H:%M:%S')
        hourly = ['daily_average_particle_sapa','daily_average_gas_sapa','daily_average_particle_ospm','daily_average_particle_esps', 'daily_average_particle_sata','daily_average_gas_sata',]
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
    
        
            

 