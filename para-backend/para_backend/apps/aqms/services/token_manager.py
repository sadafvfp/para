from django.utils import timezone
from datetime import timedelta
import requests
import os
from django.core.cache import cache
from django_redis import get_redis_connection

from ..models import AuthLog
from ..exceptions import AQMSRetryException
from .utils import get_aqms_field, get_env_var


class AQMSAuth:

    AQMS_AUTH_URL = get_env_var("AQMS_AUTH_URL")
    AQMS_AUTH_URL = "http://backend:8000/aqms/login/"

    @classmethod
    def get_token(cls, credential_id):
        USERNAME = get_aqms_field(credential_id, "username")
        PASSWORD = get_aqms_field(credential_id, "password")
        cache_200_key = f"token_{credential_id}"
        cache_400_key = f"invalid_{credential_id}"
        lock_key = f"token_lock_{credential_id}"
        redis = get_redis_connection("default")
        with redis.lock(lock_key, timeout=30, blocking_timeout=5):
            if cache.get(cache_400_key):
                return None
            token = cache.get(cache_200_key)
            if token:
                return token
            resp = requests.post(
                cls.AQMS_AUTH_URL,
                json={
                    "username": USERNAME,
                    "password": PASSWORD,
                },
                timeout=30,
            )
            status_code = resp.status_code
            if status_code == 200:
                data = resp.json()
                token = data["access_token"]
                # the default expiration is 30 minutes
                expires_in = data["expires_in"]
                cache_timeout = max(expires_in - 300, 60)
                cache.set(cache_200_key, token, cache_timeout)
                return token

            elif 400 <= status_code < 500:
                AuthLog.objects.create(
                    credential_id=credential_id,
                    status=status_code,
                    response=resp.text,
                )
                cache.set(cache_400_key, status_code, 3600)
                return None
            elif 500 <= status_code < 600:
                # so this would go to the retry of the celery task
                raise AQMSRetryException()
