from django.urls import path
from . import views

urlpatterns = [
   
  
    path('air_aqms/', views.getDataAQMS, name='getDataAQMS'),
    path('aqms_excel/', views.aqms_excel, name='aqms_excel'),
    path('history/<int:device_id>/<int:granularity>', views.DevicesListView_new.as_view()), 
  
    
]
