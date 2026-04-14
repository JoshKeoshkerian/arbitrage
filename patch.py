import re

with open("src/prediction_market_arb/adapters/kalshi.py", "r") as f:
    text = f.read()

imports = """
import base64
import time
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key
"""

auth_method = """
    def _get_auth_headers(self, path: str) -> dict[str, str]:
        if not getattr(self.settings, 'kalshi_api_key_id', None) or not getattr(self.settings, 'kalshi_private_key_path', None):
            return {}
        try:
            with open(self.settings.kalshi_private_key_path, "rb") as f:
                priv_key = load_pem_private_key(f.read(), password=None)
            ts = str(int(time.time() * 1000))
            msg = (ts + "GET" + path).encode("utf-8")
            sig = priv_key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
            return {
                "KALSHI-ACCESS-KEY": self.settings.kalshi_api_key_id,
                "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode("utf-8"),
                "KALSHI-ACCESS-TIMESTAMP": ts
            }
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning(f"Failed to generate Kalshi V2 auth headers: {exc}")
            return {}
"""

text = text.replace("import httpx", "import httpx\n" + imports)

# We only want to replace the first `def fetch_markets`
text = text.replace("    def fetch_markets", auth_method + "\n    def fetch_markets", 1)

# Replace the general events get
text = re.sub(r'client\.get\(self\.events_endpoint, params=event_params\)', 
              r'client.get(self.events_endpoint, params=event_params, headers=self._get_auth_headers("/trade-api/v2/events"))', text)

# Replace the multi-line market get
text = re.sub(r'client\.get\(\s*self\.endpoint,\s*params=\{"event_ticker": event_ticker, "limit": per_ticker_limit\},\s*\)',
              r'client.get(\n                                self.endpoint,\n                                params={"event_ticker": event_ticker, "limit": per_ticker_limit},\n                                headers=self._get_auth_headers("/trade-api/v2/markets"),\n                            )', text)

# Replace the general markets get
text = re.sub(r'client\.get\(self\.endpoint, params=params\)',
              r'client.get(self.endpoint, params=params, headers=self._get_auth_headers("/trade-api/v2/markets"))', text)

with open("src/prediction_market_arb/adapters/kalshi.py", "w") as f:
    f.write(text)
