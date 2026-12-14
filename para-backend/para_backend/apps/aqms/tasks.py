from celery import shared_task
import requests
from redis.exceptions import LockError
from aqms.services.sender_service import AQMSSenderService
from .models import HourlyQueue
from .exceptions import AQMSRetryException


@shared_task(
    autoretry_for=(
        requests.exceptions.ConnectionError,
        requests.exceptions.Timeout,
        LockError,
        AQMSRetryException,
    ),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_kwargs={"max_retries": 4},
)
def aqms_send(queue_obj_id):
    queue_obj = HourlyQueue.objects.get(pk=queue_obj_id)
    AQMSSenderService.send(queue_obj)


@shared_task
def hourly_data_send():
    queue_objects = HourlyQueue.objects.all()
    for i in queue_objects:
        aqms_send.delay(queue_obj_id=i.pk)
