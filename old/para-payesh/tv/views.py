from django.shortcuts import render

# Create your views here.
from rest_framework.response import Response

from rest_framework.decorators import api_view
from payesh.models import *
# in bayyd bshe payesh
from api.serializers import *
from . models import *
from django.http import HttpResponse, HttpResponseNotFound


def savePAGA(model, requestt):
    paga = model(
        a=float(requestt.GET.get("a")),
        b=float(requestt.GET.get("b")),
        c=float(requestt.GET.get("c")),
        d=float(requestt.GET.get("d")),
        e=float(requestt.GET.get("e")),
    )
    paga.save()        

def get_paga(request):
    savePAGA(Testt_PAGA, request)
    return HttpResponse("row is inserted")

@api_view(["GET"])
def getData(request):
    if request.GET.get("token")== Toke.objects.get(id=2).token:
         queryset = SAPA_106.objects.last()
         serializer = SAPATVserializer(queryset)
         return Response(serializer.data)
    else:
        return HttpResponse("not authorized")
        

    
@api_view(["GET"])    
def show_paga(request):
    queryset=Testt_PAGA.objects.last()
    serializer = PAGAserializer(queryset)
    return Response(serializer.data)
    
    
   