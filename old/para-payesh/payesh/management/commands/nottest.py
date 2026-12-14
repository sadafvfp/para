from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
import json
from django.db.models import Avg 
from payesh.models import *
from django.http import HttpResponse, HttpResponseNotFound
import requests
from datetime import datetime, timedelta
from django.db.models import Avg 
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
import base64
import time
from requests.adapters import HTTPAdapter, Retry
import logging
import time
from api.serializers import *



class Command(BaseCommand):
    help = 'Calculate and send hourly averages for sensor data'
 
    def handle(self, *args, **kwargs):
        payload={'username': 'fanpaya','password':'fanp@yADo3pa3$','grant_type':'password'}

        r1 = requests.post("https://aqms.doe.ir/Service/v1/login/", data=payload)

        print(r1.json())

 