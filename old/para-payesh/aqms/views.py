
from rest_framework.response import Response
from rest_framework.decorators import api_view,permission_classes,authentication_classes
from payesh.models import *
from .serializers import *
from api.serializers import *
from datetime import datetime , timedelta
import xlsx_streaming
from rest_framework.views import APIView
from rest_framework.generics import ListAPIView
from rest_framework.authentication import TokenAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.permissions import IsAuthenticated
from django.db import connections, OperationalError
from django.http import JsonResponse
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.http import StreamingHttpResponse
from jalali_date import datetime2jalali
from rest_framework import permissions
from rest_framework.exceptions import APIException
import jdatetime

        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def getDataAQMS(request):
    granularity = int(request.GET.get("granularity"))
    
    if granularity == 3:
    
        raw_sql_query_1 = """
        SELECT distinct on (device_id)
        created_datetime as ccreated_datetime,
        *
        FROM device_aqms_12
        order by device_id desc,created_datetime desc
        """
    elif granularity ==4:
    
        raw_sql_query_1 = """
        SELECT distinct on (device_id)
        created_datetime as ccreated_datetime,
        *
        FROM device_aqms_24
        order by device_id desc,created_datetime desc
        """
    

    try:
       with connections['default'].cursor() as cursor:
            cursor.execute(raw_sql_query_1)
            rows = cursor.fetchall()
            columns = [col[0] for col in cursor.description]
            
            # Convert rows (tuples) to dictionaries using the column names
            results = [dict(zip(columns, row)) for row in rows]
            
            
         
         
            
            serialized_aqms= AQMSserializer(results,many=True)

            
            return Response(
                {
                    "data": serialized_aqms.data,

                }
            )
    except OperationalError as e:
        return Response('there is problem')
    


        
@api_view(["GET"])
@authentication_classes([TokenAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def aqms_excel(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    device_id = int(request.GET.get('device_id'))
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    granularity=int(request.GET.get("granularity"))

    template="template_aqms.xlsx"

        
    if int(request.GET.get("granularity")) ==4:
        raw_sql_query = """
                        SELECT
                            time_bucket_gapfill('1 hour', created_datetime) as ccreated_datetime,
                            device_id,
                            so2,
                            no2,
                            o3,
                            co,
                            pm10,
                            pm25,
                            aqi,
                            pollutant
                        FROM
                            device_aqms_24
                        WHERE
                            created_datetime BETWEEN %s AND %s AND device_id = %s 
                        ORDER BY created_datetime DESC
                            
                        """
    
    elif int(request.GET.get("granularity")) ==3:
        raw_sql_query = """
                        SELECT
                    time_bucket_gapfill('1 hour', created_datetime) as ccreated_datetime,
                    device_id,
                    so2,
                    no2,
                    o3,
                    co,
                    pm10,
                    pm25,
                    aqi,
                    pollutant
                        
                FROM
                    device_aqms_12
                WHERE
                    created_datetime BETWEEN %s AND %s AND device_id = %s
                ORDER BY created_datetime DESC
                            
                        """ 
    try:                    
        with connections['default'].cursor() as cursor:
                cursor.execute(raw_sql_query,[start_date, end_date,device_id])
                rows = cursor.fetchall()
                columns = [col[0] for col in cursor.description]
                
                # Convert rows (tuples) to dictionaries using the column names
                results = [dict(zip(columns, row)) for row in rows]
                
                serialized_aqms= AQMSexcelserializer(results,many=True)
        qs=[]
    
        # result = Device_SAPA_Abstract.objects.raw(raw_sql_query,[start_date, end_date,device_id])
        for item in serialized_aqms.data:
            flattened_row = dict(item)
            if 'ccreated_datetime' in flattened_row and flattened_row['ccreated_datetime']:
                gregorian_datetime_str = flattened_row['ccreated_datetime']
                gregorian_datetime = datetime.strptime(gregorian_datetime_str, '%Y-%m-%dT%H:%M:%S')
                jalali_datetime = jdatetime.datetime.fromgregorian(datetime=gregorian_datetime).strftime('%Y-%m-%d %H:%M:%S')
                flattened_row['ccreated_datetime'] = jalali_datetime# Convert OrderedDict to a plain dictionary
            qs.append(flattened_row.values())
 
        with open(template, "rb") as template:
                stream = xlsx_streaming.stream_queryset_as_xlsx(qs, template,batch_size=50)
    
        response = StreamingHttpResponse(
                        stream,
                        content_type="application/vnd.xlsxformats-officedocument.spreadsheetml.sheet",
                    )
        response["Content-Disposition"] = f"attachment; filename={str(datetime2jalali(datetime.now()))}.xlsx"
        # return Response(qs)
        return response
    except Exception as e:
        return Response('error')
  

class DevicesListView_new(ListAPIView):
    permission_classes = (IsAuthenticated,)
    authentication_classes=(TokenAuthentication,JWTAuthentication,)
    serializer_class = AQMSserializer
    def get_queryset(self):
        
        start_date_str = self.request.GET.get('start_date', (datetime.now() - timedelta(days=60)).strftime('%Y-%m-%d %H:%M:%S'))
        end_date_str = self.request.GET.get('end_date', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d %H:%M:%S')
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d %H:%M:%S')
    
        id=int(self.kwargs["device_id"])
        granularity = int(self.kwargs["granularity"])
        
        if granularity == 3 :
            sapa_query='''
            SELECT
                    time_bucket_gapfill('1 hour', created_datetime) as ccreated_datetime,
                    device_id,
                    avg( pm10) as pm10,
                    avg(pm25) as pm25,
                    avg(so2) as so2,
                    avg(no2) as no2,
                    avg(co) as co,
                    avg(o3) as o3,
                    avg(aqi) as aqi
                    FROM device_aqms_12
                    where created_datetime BETWEEN %s and %s and device_id= %s
                    group by ccreated_datetime,device_id
                    ORDER BY created_datetime DESC
            '''
        elif granularity ==4:
            sapa_query='''
            select
                    time_bucket_gapfill('1 hour', created_datetime) as ccreated_datetime,
                    device_id,
                   avg( pm10) as pm10,
                   avg(pm25) as pm25,
                    avg(so2) as so2,
                    avg(no2) as no2,
                    avg(co) as co,
                    avg(o3) as o3,
                    avg(aqi) as aqi
                    FROM device_aqms_24
                    where created_datetime BETWEEN %s and %s and device_id= %s
					group by ccreated_datetime,device_id
                    ORDER BY ccreated_datetime DESC
            '''
        
       
        try:
           with connections['default'].cursor() as cursor:
                cursor.execute(sapa_query,[start_date,end_date,id])
                rows = cursor.fetchall()
                columns = [col[0] for col in cursor.description]
                
                # Convert rows (tuples) to dictionaries using the column names
                results = [dict(zip(columns, row)) for row in rows]
                return results
                
        except Exception as e:
            
            raise APIException({'error': "error"})
            
            



    
              










