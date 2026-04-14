import httpx
import time
import base64
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key

def get_auth_headers(key_id, key_path, method, path):
    with open(key_path, "rb") as f:
        priv_key = load_pem_private_key(f.read(), password=None)
    ts = str(int(time.time() * 1000))
    msg = (ts + method + path).encode('utf-8')
    sig = priv_key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
    return {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode('utf-8'),
        "KALSHI-ACCESS-TIMESTAMP": ts
    }

key_id = "9f59fe5e-2581-4cf0-b57c-2db63995cf3f"
key_path = "keys/kalshi.pem"
path = "/trade-api/v2/events"

with httpx.Client() as client:
    for i in range(20):
        headers = get_auth_headers(key_id, key_path, "GET", path)
        resp = client.get("https://api.elections.kalshi.com" + path + "?status=open&limit=5", headers=headers)
        print(resp.status_code, end=" ")
print()
