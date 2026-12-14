from django.urls import path
from . import views
from rest_framework_simplejwt.views import TokenRefreshView
from .views import CustomTokenObtainPairView,UserStatusView,GetCSRFToken

urlpatterns = [ 
    path("test-opsga/",views.TestOPSGAListView.as_view()),
    path('post-test/', views.post_arshia, name='post_arshia'),
    path("csrf-ensure/",GetCSRFToken.as_view()),
    path('token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('user_status',UserStatusView.as_view(),name='userStatusView'),
    path('estesna_list/', views.EstesnaListView.as_view(), name='estesna_list'),
    path('multigas_list/', views.MultiGasListView.as_view(), name='multigas_list'),
    path('air_12/', views.getDataAir_12, name='getDataAir_12'),
    path('air_24/', views.getDataAir_24, name='getDataAir_24'),
    path('ospl_leq/', views.ospl_leq, name='ospl_leq'),
    path('weather_daily/', views.getDataWeather_daily, name='getDataWeather_daily'),
    path('sapa_excel/', views.sapa_excel, name='sapa_excel'),
    path('kit_excel/', views.kit_excel, name='kit_excel'),
    path('ospl_excel/', views.ospl_excel, name='ospl_excel'),
    path('ospm_excel/', views.ospm_excel, name='ospm_excel'),
    path('esps_excel/', views.esps_excel, name='esps_excel'),
    path('multigas_excel/', views.MultiGasExcel.as_view(), name='multigas_excel'),
    path('sata_excel/', views.sata_excel, name='sata_excel'),
    path('SATA2_excel/', views.sata2_excel, name='sata2_excel'),
    path('opsga_excel/', views.opsga_excel, name='opsga_excel'),
    path('test_bnzn/', views.getDataTestCar),
    path('test_3mintes',views.getTest_3minutes),
    path('weather_3minutes',views.getDataSata2_3minutes),
    path('air_3minutes',views.getDataAir_3minutes),
    path('sound_3minutes',views.getDataSound_3minutes),
    # path('kithava_3minutes',views.getKitHava_3minutes),
    path('air_hourly/', views.getDataAir_hourly),
    path('air_daily/', views.getDataAir_daily),
    path('stack/', views.getDataStack),
    path("info/", views.display_information),
    path("info_test/", views.display_informationTest),
    # path('KitHava/', views.KitListView.as_view()),
    path('history/<str:device>/<int:device_id>/<int:granularity>', views.DevicesListView_new.as_view()), 
    path('test/<str:device>/<int:device_id>', views.DevicesTestListView.as_view()),
    
]
