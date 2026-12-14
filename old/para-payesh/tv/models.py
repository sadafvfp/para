import datetime
from uuid import uuid4
from django.db import models

# Create your models here.
class Toke(models.Model):

    token = models.CharField(max_length=60, unique=True,db_index=True)
    name= models.BigIntegerField(unique=True)


    def save(self, *args, **kwargs):
        rand_token = uuid4()
        tokenn = str(rand_token) +str(datetime.datetime.timestamp(datetime.datetime.now()))
        self.token = tokenn

        super(Toke, self).save(*args, **kwargs)
        
class Testt_PAGA(models.Model):
    created_datetime = models.DateTimeField(null=True,auto_now_add=True)
    a= models.FloatField()
    b=models.FloatField()
    c=models.FloatField()
    d=models.FloatField()
    e=models.FloatField()

