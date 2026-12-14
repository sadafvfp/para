from Cryptodome.Cipher import AES
from Cryptodome.Util.Padding import pad
from Cryptodome.Util.Padding import unpad
import base64
import json
from .utils import get_aqms_field


def get_credentials(credential_id):
    return (
        base64.b64decode(get_aqms_field(credential_id, "key")),
        base64.b64decode(get_aqms_field(credential_id, "iv")),
    )


def encrypt(payload, credential_id):
    key, iv = get_credentials(credential_id)
    json_data = json.dumps(payload)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    encrypted = cipher.encrypt(pad(json_data.encode("utf-8"), AES.block_size))
    return base64.b64encode(encrypted).decode("utf-8")


def decrypt(encrypted_data, credential_id):
    key, iv = get_credentials(credential_id)
    encrypted_data_bytes = base64.b64decode(encrypted_data.encode("utf-8"))
    cipher = AES.new(key, AES.MODE_CBC, iv)
    decrypted = unpad(cipher.decrypt(encrypted_data_bytes), AES.block_size)
    return json.loads(decrypted.decode("utf-8"))
