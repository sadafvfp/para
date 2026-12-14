from ...device.models import OSPL, OSPLC1
from ...device.constants import SOUND_THRESHOLD
from ..serializers import OSPLSerializer, OSPLC1Serializer
from .base import BaseInsertDataAPIView


class OSPLAPIView(BaseInsertDataAPIView):
    device_type = "OSPL"
    queryset = OSPL.objects.all()
    serializer_class = OSPLSerializer
    map_dict = {
        "name": "device_id",
        "pm10": "leq",
        "no2": "pressure",
        "hum": "humidity",
        "min": "spl_min",
        "max": "spl_max",
    }
    sensor_threshold = SOUND_THRESHOLD


class OSPLC1APIView(BaseInsertDataAPIView):
    device_type = "OSPLC1"
    queryset = OSPLC1.objects.all()
    serializer_class = OSPLC1Serializer
    map_dict = {"name": "device_id"}
