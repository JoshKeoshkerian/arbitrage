import requests
import json
res = requests.get("https://www.predictit.org/api/marketdata/all/")
data = res.json()
cats = data.get("markets", [])
if cats:
    print(json.dumps(cats[0]["contracts"][0], indent=2))
