from django.db import models
from django.db import models,connections
from django_jalali.db import models as jmodels
from paraPayesh.AQICalculator import AQICalculator
from django.utils.text import slugify
from datetime import datetime as dt
from datetime import timedelta
from django_jalali.db.models import datetime as jdatetime
import math
from django.contrib.auth.models import User

class DeviceInfo(models.Model):
    
    class Meta:
        unique_together = ('device', 'device_id',)
        
    device=models.CharField(max_length=10,db_index=True)
    device_id=models.IntegerField()
    is_kit=models.BooleanField(default=False)
    is_test= models.BooleanField()
    is_opm= models.BooleanField(default=False)
    interpolate = models.BooleanField(default=True)
    is_aqms = models.BooleanField(default=False,db_index= True)
    aqms_id = models.IntegerField(null = True, blank = True)
    user= models.ForeignKey(User,on_delete=models.SET_NULL,null=True,blank=True,db_index=True)
    latitude = models.FloatField(null=True,blank=True)
    longitude = models.FloatField(null=True,blank=True)
    province = models.CharField(max_length=100,null=True,blank=True)
    city= models.CharField(max_length=100,null=True,blank=True)
    stationName = models.CharField(max_length=150,null=True,blank=True)
    aqms_credentails= models.IntegerField(null = True, blank = True)
    slug = models.SlugField(default='',null=True,blank=True,db_index=True,allow_unicode="utf-8",max_length=200,unique=True)
    def __str__(self) -> str:
        return f"{self.device}_{self.device_id}"
    def save(self,*args,**kwargs):
        slug = self.device +" " + str(self.device_id)
        if (self.device == "SAPA" and self.device_id >= 131) or (self.device == "OSPM" and self.device_id >= 115):
            self.is_opm = True
        if self.is_test:
            self.slug=slugify(slug, allow_unicode=True)
        else:
            if self.stationName:
                slug = self.stationName  +" " + self.city  +" " + self.province
                self.slug=slugify(slug, allow_unicode=True)
            else:
                self.slug = None
        if self.is_aqms and self.aqms_id is not None :
            TrackAQMS.objects.get_or_create(aqms_id=self.aqms_id)
        super().save()
        

class TrackAQMS(models.Model):
    aqms_id = models.IntegerField(null = True, blank = True,unique=True)
    lst = models.DateTimeField(null=True,blank=True)
    datetime = models.DateTimeField(null=True,blank=True)

class Device_ESPS(models.Model):
    created_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    class Meta:
        managed = False
        db_table = 'device_esps'
        constraints = [
            models.UniqueConstraint(
                fields=['created_datetime', 'device_id'], name='combination_esps_pks'
            )
        ]
        
    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi] if aqi is not None]

        if not aqi_values:
            return None

        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if not aqi  or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"

class Device_OSPM(models.Model):
    created_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    class Meta:
        managed = False
        db_table = 'device_ospm'
        constraints = [
            models.UniqueConstraint(
                fields=['created_datetime', 'device_id'], name='combination_ospm_pks'
            )
        ]
        
    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi] if aqi is not None]

        if not aqi_values:
            return None

        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if not aqi or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"

class Device_SAPA(models.Model):
    created_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    so2 = models.DecimalField(max_digits=10,decimal_places=2)
    no2 = models.DecimalField(max_digits=10,decimal_places=2)
    o3 = models.DecimalField(max_digits=10,decimal_places=2)
    co = models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    class Meta:
        managed = False
        db_table = 'device_sapa'
        constraints = [
            models.UniqueConstraint(
                fields=['created_datetime', 'device_id'], name='combination_sapa_pks'
            )
        ]

    def COAQI(self):
        if self.co is None:
            return None
        co_float = float(self.co)
        return round(AQICalculator.CO(co_float), 2)

    def O3AQI(self):
        if self.o3 is None:
            return None
        o3_float = float(self.o3)
        return round(AQICalculator.O3(o3_float), 2)

    def NO2AQI(self):
        if self.no2 is None:
            return None
        no2_float = float(self.no2)
        return round(AQICalculator.NO2(no2_float), 2)

    def SO2AQI(self):
        if self.so2 is None:
            return None
        so2_float = float(self.so2)
        return round(AQICalculator.SO2(so2_float), 2)

    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        so2_aqi = self.SO2AQI()
        no2_aqi = self.NO2AQI()
        o3_aqi = self.O3AQI()
        co_aqi = self.COAQI()
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi] if aqi is not None]

        if not aqi_values:
            return None

        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if not aqi  or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"
        elif aqi == self.SO2AQI():
            return "SO2"
        elif aqi == self.O3AQI():
            return "O3"
        elif aqi == self.COAQI():
            return "CO"
        elif aqi == self.NO2AQI():
            return "NO2"
            

class Device_SATA(models.Model):
    created_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    so2 = models.DecimalField(max_digits=10,decimal_places=2)
    no2 = models.DecimalField(max_digits=10,decimal_places=2)
    o3 = models.DecimalField(max_digits=10,decimal_places=2)
    co = models.DecimalField(max_digits=10,decimal_places=2)
    pressure = models.DecimalField(max_digits=10,decimal_places=2) 
    winddirection=models.DecimalField(max_digits=10,decimal_places=2)
    windspeed=models.DecimalField(max_digits=10,decimal_places=2)
    spl=models.DecimalField(max_digits=10,decimal_places=2)
    tvoc=models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    class Meta:
        managed = False
        db_table = 'device_sata'
        constraints = [
            models.UniqueConstraint(
                fields=['created_datetime', 'device_id'], name='combination_sata_pks'
            )
        ]
    def COAQI(self):
        if self.co is None:
            return None
        co_float = float(self.co)
        return round(AQICalculator.CO(co_float), 2)

    def O3AQI(self):
        if self.o3 is None:
            return None
        o3_float = float(self.o3)
        return round(AQICalculator.O3(o3_float), 2)

    def NO2AQI(self):
        if self.no2 is None:
            return None
        no2_float = float(self.no2)
        return round(AQICalculator.NO2(no2_float), 2)

    def SO2AQI(self):
        if self.so2 is None:
            return None
        so2_float = float(self.so2)
        return round(AQICalculator.SO2(so2_float), 2)

    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        so2_aqi = self.SO2AQI()
        no2_aqi = self.NO2AQI()
        o3_aqi = self.O3AQI()
        co_aqi = self.COAQI()
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi] if aqi is not None]

        if not aqi_values:
            return None

        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if not aqi  or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"
        elif aqi == self.SO2AQI():
            return "SO2"
        elif aqi == self.O3AQI():
            return "O3"
        elif aqi == self.COAQI():
            return "CO"
        elif aqi == self.NO2AQI():
            return "NO2"
    
class Device_OSPL(models.Model):
    created_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    spl=models.DecimalField(max_digits=10,decimal_places=2)
    pressure_amb=models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    class Meta:
        managed = False
        db_table = 'device_ospl'
        constraints = [
            models.UniqueConstraint(
                fields=['created_datetime', 'device_id'], name='combination_ospl_pks'
            )
        ]
        
class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    is_company_member = models.BooleanField(default=False)

    def __str__(self):
        return self.user.username
    def get_devices(self):
        devices = DeviceInfo.objects.filter(user=self.user).values("device","device_id")
        list_a=[]
        for i in devices:
             list_a.append(f'{i["device"]}_{i["device_id"]}')
        return list_a

class Device_OPSGA(models.Model):
    class Meta:
        managed = False
        db_table = 'device_opsga'
        constraints = [
            models.UniqueConstraint(
                fields=['created_datetime', 'device_id'], name='combination_opsga_pks'
            )
        ]
    created_datetime = models.DateTimeField(primary_key=True) 
    device_id = models.IntegerField()
    co = models.DecimalField(max_digits=10,decimal_places=2)
    no = models.DecimalField(max_digits=10,decimal_places=2)
    no2 = models.DecimalField(max_digits=10,decimal_places=2)
    so2 = models.DecimalField(max_digits=10,decimal_places=2)
    flow = models.DecimalField(max_digits=10,decimal_places=2)
    o2 = models.DecimalField(max_digits=10,decimal_places=2)
    h2s = models.DecimalField(max_digits=10,decimal_places=2)
    dust = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    amb = models.DecimalField(max_digits=10,decimal_places=2)
    

class Device_OPSGA_Abstract(models.Model):
    # class Meta:
    #     abstract = True
    ccreated_datetime = models.DateTimeField(primary_key=True) 
    device_id = models.IntegerField()
    co = models.DecimalField(max_digits=10,decimal_places=2)
    no = models.DecimalField(max_digits=10,decimal_places=2)
    no2 = models.DecimalField(max_digits=10,decimal_places=2)
    so2 = models.DecimalField(max_digits=10,decimal_places=2)
    flow = models.DecimalField(max_digits=10,decimal_places=2)
    o2 = models.DecimalField(max_digits=10,decimal_places=2,null = True)
    h2s = models.DecimalField(max_digits=10,decimal_places=2)
    dust = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    amb = models.DecimalField(max_digits=10,decimal_places=2)
 
class OPEDA_102(models.Model):
    class Meta:
        verbose_name_plural = "OPEDA_102"

    stationID = 102

    cityy = "نور"
    stationNamee = "شرکت تعاونی تولیدی دانه بندی شن و ماسه دویست و هشت چمستان نور"
    provincee = "مازندران"
    latitudee = 36.4323819
    longitudee = 52.1244337
    device = ""
    tsp = models.FloatField()
    flow = models.FloatField()
    pressure = models.FloatField()
    created_datetime = models.DateTimeField(primary_key=True,auto_now_add=True)


    def save(self, *args, **kwargs):

        super(OPEDA_102, self).save(*args, **kwargs)
        
    def display_datetime(self):
        time = f"{str(self.created_datetime.date())} {(format(self.created_datetime.hour,'02d'))}:{(format(self.created_datetime.minute // 15 * 15, '02d'))}:00"
        formatt = "%Y-%m-%d %H:%M:%S"
        displayy_datetime = jdatetime.datetime.strptime(time, formatt)
        return displayy_datetime
 
    def stationName(self):
        return self.stationNamee

    def city(self):
        return self.cityy

    def province(self):
        return self.provincee

    def idStation(self):
        return self.stationID

    def latitude(self):
        return self.latitudee

    def longitude(self):
        return self.longitudee

    def routeUrl(self):
        slug = self.stationNamee +" " + "شهر"+ " " + self.cityy
        
        return slugify(slug, allow_unicode=True)
    def device(self):
        return "OPEDA"
        
        
class BNZNAbstract(models.Model):
    class Meta:
        abstract = True

    B = models.FloatField()
    temp=models.FloatField()
    CO=models.FloatField()
    press = models.FloatField()
    created_datetime = models.DateTimeField(primary_key=True,auto_now_add=True)
    
    def device(self):
        return "BNZN"
    def display_datetime(self):
        time = f"{str(self.created_datetime.date())} {(format(self.created_datetime.hour,'02d'))}:{(format(self.created_datetime.minute // 3 * 3, '02d'))}:00"
        formatt = "%Y-%m-%d %H:%M:%S"
        displayy_datetime = jdatetime.datetime.strptime(time, formatt)
        return displayy_datetime
        
        
class BNZN_101(BNZNAbstract):
    class Meta:
        verbose_name_plural = "BNZN_101"

    stationID = 101

    cityy = "باغستان"
    stationNamee = "خادم آباد"
    provincee = "تهران"
    latitudee = 35.6449866
    longitudee = 51.1316143
        
    def stationName(self):
        return self.stationNamee

    def city(self):
        return self.cityy

    def province(self):
        return self.provincee

    def idStation(self):
        return self.stationID

    def latitude(self):
        return self.latitudee

    def longitude(self):
        return self.longitudee

    def routeUrl(self):
        slug = self.device() + str(self.stationID)
        
        return slugify(slug, allow_unicode=True)  
        
class BNZN_102(BNZNAbstract):
    class Meta:
        verbose_name_plural = "BNZN_102"

    stationID = 102

    cityy = "باغستان"
    stationNamee = "خادم آباد2"
    provincee = "تهران"
    latitudee = 35.6449866
    longitudee = 51.1316143
        
    def stationName(self):
        return self.stationNamee

    def city(self):
        return self.cityy

    def province(self):
        return self.provincee

    def idStation(self):
        return self.stationID

    def latitude(self):
        return self.latitudee

    def longitude(self):
        return self.longitudee

    def routeUrl(self):
        slug = self.device() + str(self.stationID)
        
        return slugify(slug, allow_unicode=True) 

class KitHava(models.Model):
    

    spl = models.FloatField()
    voc=models.FloatField()
    pressure = models.FloatField()
    created_datetime = models.DateTimeField(primary_key=True,auto_now_add=True)
    device = models.IntegerField()
    device_id = models.IntegerField()
    
    def display_datetime(self):
        time = f"{str(self.created_datetime.date())} {(format(self.created_datetime.hour,'02d'))}:{(format(self.created_datetime.minute // 3 * 3, '02d'))}:00"
        formatt = "%Y-%m-%d %H:%M:%S"
        displayy_datetime = jdatetime.datetime.strptime(time, formatt)
        return displayy_datetime

        
class Device_SAPA_Abstract(models.Model):
    ccreated_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    so2 = models.DecimalField(max_digits=10,decimal_places=2)
    no2 = models.DecimalField(max_digits=10,decimal_places=2)
    o3 = models.DecimalField(max_digits=10,decimal_places=2)
    co = models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    def COAQI(self):
        if self.co is None:
            return None
        co_float = float(self.co)
        return round(AQICalculator.CO(co_float), 2)

    def O3AQI(self):
        if self.o3 is None:
            return None
        o3_float = float(self.o3)
        return round(AQICalculator.O3(o3_float), 2)

    def NO2AQI(self):
        if self.no2 is None:
            return None
        no2_float = float(self.no2)
        return round(AQICalculator.NO2(no2_float), 2)

    def SO2AQI(self):
        if self.so2 is None:
            return None
        so2_float = float(self.so2)
        return round(AQICalculator.SO2(so2_float), 2)

    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        so2_aqi = self.SO2AQI()
        no2_aqi = self.NO2AQI()
        o3_aqi = self.O3AQI()
        co_aqi = self.COAQI()
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi] if aqi is not None]
        if self.device_id in [131,132] :
            aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi] if aqi is not None]
            

        if not aqi_values:
            return None

        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if not aqi  or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"
        elif aqi == self.SO2AQI():
            return "SO2"
        elif aqi == self.O3AQI():
            return "O3"
        elif aqi == self.COAQI():
            return "CO"
        elif aqi == self.NO2AQI():
            return "NO2"

class Device_ESPS_Abstract(models.Model):
    ccreated_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi] if aqi is not None]
        if not aqi_values:
            return None
        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if not aqi or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"
                
                
class Device_OSPM_Abstract(models.Model):
    ccreated_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi] if aqi is not None]
        if not aqi_values:
            return None
        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if  not aqi  or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"
            
class Device_SATA2(models.Model):
    created_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    solar_radiation = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    rain = models.DecimalField(max_digits=10,decimal_places=2)
    snow = models.DecimalField(max_digits=10,decimal_places=2)
    evaporation = models.DecimalField(max_digits=10,decimal_places=2)
    wind_speed = models.DecimalField(max_digits=10,decimal_places=2)
    wind_direction = models.DecimalField(max_digits=10,decimal_places=2)
    soil_temperature = models.DecimalField(max_digits=10,decimal_places=2)
    soil_moisture = models.DecimalField(max_digits=10,decimal_places=2)
    
    class Meta:
        managed = False
        db_table = 'device_sata2'
        constraints = [
            models.UniqueConstraint(
                fields=['created_datetime', 'device_id'], name='combination_sata2_pks'
            )
        ]

    
class Device_SATA_Abstract(models.Model):
    ccreated_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    pm10 = models.DecimalField(max_digits=10,decimal_places=2)
    pm25 = models.DecimalField(max_digits=10,decimal_places=2)
    so2 = models.DecimalField(max_digits=10,decimal_places=2)
    no2 = models.DecimalField(max_digits=10,decimal_places=2)
    o3 = models.DecimalField(max_digits=10,decimal_places=2)
    co = models.DecimalField(max_digits=10,decimal_places=2)
    pressure = models.DecimalField(max_digits=10,decimal_places=2) 
    winddirection=models.DecimalField(max_digits=10,decimal_places=2)
    windspeed=models.DecimalField(max_digits=10,decimal_places=2)
    spl=models.DecimalField(max_digits=10,decimal_places=2)
    tvoc=models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)
    
    
    def COAQI(self):
        if self.co is None:
            return None
        co_float = float(self.co)
        return round(AQICalculator.CO(co_float), 2)

    def O3AQI(self):
        if self.o3 is None:
            return None
        o3_float = float(self.o3)
        return round(AQICalculator.O3(o3_float), 2)

    def NO2AQI(self):
        if self.no2 is None:
            return None
        no2_float = float(self.no2)
        return round(AQICalculator.NO2(no2_float), 2)

    def SO2AQI(self):
        if self.so2 is None:
            return None
        so2_float = float(self.so2)
        return round(AQICalculator.SO2(so2_float), 2)

    def PM25AQI(self):
        if self.pm25 is None:
            return None
        pm25_float = float(self.pm25)
        return round(AQICalculator.PM25(pm25_float), 2)

    def PM10AQI(self):
        if self.pm10 is None:
            return None
        pm10_float = float(self.pm10)
        return round(AQICalculator.PM10(pm10_float), 2)

    def AQI(self):
        pm10_aqi = self.PM10AQI()
        pm25_aqi = self.PM25AQI()
        so2_aqi = self.SO2AQI()
        no2_aqi = self.NO2AQI()
        o3_aqi = self.O3AQI()
        co_aqi = self.COAQI()
        aqi_values = [aqi for aqi in [pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi] if aqi is not None]

        if not aqi_values:
            return None

        return max(aqi_values)

    def mainPollutant(self):
        aqi = self.AQI()
        if not aqi or aqi == 0:
            return None
        if aqi == self.PM25AQI():
            return "PM2.5"
        elif aqi == self.PM10AQI():
            return "PM10"
        elif aqi == self.SO2AQI():
            return "SO2"
        elif aqi == self.O3AQI():
            return "O3"
        elif aqi == self.COAQI():
            return "CO"
        elif aqi == self.NO2AQI():
            return "NO2"
                
class Device_OSPL_Abstract(models.Model):
    ccreated_datetime = models.DateTimeField(primary_key=True)
    device_id=models.IntegerField()
    spl=models.DecimalField(max_digits=10,decimal_places=2)
    pressure_amb=models.DecimalField(max_digits=10,decimal_places=2)
    humidity = models.DecimalField(max_digits=10,decimal_places=2)
    temperature = models.DecimalField(max_digits=10,decimal_places=2)

class TestSensorData(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    data = models.JSONField() 
    
class WeightingFactors(models.Model):
    device = models.ForeignKey(DeviceInfo, on_delete=models.CASCADE)
    pm10 = models.FloatField(default=0, blank=True)
    pm25 = models.FloatField(default=0, blank=True)
    so2 = models.FloatField(default=0, blank=True)
    no2 = models.FloatField(default=0, blank=True)
    o3 = models.FloatField(default=0, blank=True)
    co = models.FloatField(default=0, blank=True)

    def checksum(self):
        sum = self.pm10 + self.pm25 + self.so2 + self.no2 + self.o3 + self.co
        return sum
        
class Estesna(models.Model):
    created_datetime = models.DateTimeField(primary_key=True,auto_now_add= True)
    voc= models.FloatField(null=True, blank=True)
    alcohol= models.FloatField(null=True, blank=True)
    pressure= models.FloatField(null=True, blank=True)
    
class MultiGas(models.Model):
    created_datetime = models.DateTimeField(primary_key=True,auto_now_add= True)
    device_id=models.IntegerField(null=True, blank=True)
    device = models.CharField(max_length=100,null=True, blank=True)
    voc= models.FloatField(null=True, blank=True)
    nh3= models.FloatField(null=True, blank=True)
    

class OSPLC1(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    data = models.JSONField()   


class PHmeter(models.Model):
    created_datetime = models.DateTimeField(primary_key=True,auto_now_add= True)
    status= models.SmallIntegerField(null=True, blank=True)
    ph= models.FloatField(null=True, blank=True)
    ph_min= models.FloatField(null=True, blank=True)
    ph_max= models.FloatField(null=True, blank=True)
    ph_avg= models.FloatField(null=True, blank=True)
    device_id=models.IntegerField(null=True, blank=True)
    temperature= models.FloatField(null=True, blank=True)
    temperature_min= models.FloatField(null=True, blank=True)
    temperature_max= models.FloatField(null=True, blank=True)
    temperature_avg= models.FloatField(null=True, blank=True)
    error_code= models.SmallIntegerField(null=True, blank=True)
    
    class Meta:
        managed = False
        db_table = 'device_phmeter'