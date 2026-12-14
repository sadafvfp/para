from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
from django.db import connections, OperationalError
from time import sleep

class Command(BaseCommand):
    help = 'Calculate 8-hour average'
    
    def handle(self, *args, **kwargs):
        # Calculate the time window for the previous hour
        
        now = datetime.now()
        
        # Check if the current hour is 10:00, 18:00, or 02:00
        if now.hour in [2, 10, 18]:
            old_start_time = now - timedelta(days=5)
            start_time = datetime(old_start_time.year, old_start_time.month, old_start_time.day, old_start_time.hour, 0)
            end_time = datetime(now.year, now.month, now.day, now.hour, 0)
    
            start_date_str = start_time.strftime('%Y-%m-%d %H:%M:%S')
            end_date_str = end_time.strftime('%Y-%m-%d %H:%M:%S')
            eight_hour = ['eight_hour_average_sapa','eight_hour_average_sata']
            raw_sql_query = f"""
            CALL refresh_continuous_aggregate(%s, %s , %s);
            """
            
    
            for i in eight_hour:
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
        else:
            print("Current hour is not 02:00, 10:00, or 18:00. Skipping the calculation.")
