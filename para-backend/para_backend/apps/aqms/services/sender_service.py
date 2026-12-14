from django.db import transaction
import requests
from django.core.cache import cache
from .encrypton_service import encrypt, decrypt
from .token_manager import AQMSAuth
from ..models import InsertLog
from .utils import get_env_var
from ..exceptions import AQMSRetryException


class AQMSSenderService:

    # SEND_URL = get_env_var("SEND_URL")
    SEND_URL = "http://backend:8000/aqms/insert/"

    @classmethod
    def send(cls, queue_obj):
        credential_id = queue_obj.credential_id

        token = AQMSAuth.get_token(credential_id)
        if not token:
            return False

        encrypted_payload = encrypt(
            payload=queue_obj.payload, credential_id=credential_id
        )

        response = requests.post(
            cls.SEND_URL,
            json={"Data": encrypted_payload, "StationId": queue_obj.aqms_id},
            headers={"Authorization": f"Bearer {token}"},
            timeout=40,
        )

        return cls.handle_response(queue_obj=queue_obj, response=response)

    @classmethod
    def handle_response(cls, queue_obj, response):
        credential_id = queue_obj.credential_id
        # According to the API documentation, 404 indicates an expired token.
        if response.status_code == 404:
            cache.delete(f"token_{credential_id}")
            raise AQMSRetryException()
        if 500 <= response.status_code < 600:
            raise AQMSRetryException()
        if response.status_code != 200:

            return False

        decrypted_response = decrypt(response.json()["data"], credential_id)
        with transaction.atomic():
            InsertLog.objects.create(aqms=queue_obj.aqms, response=decrypted_response)
            queue_obj.delete()
        return True
