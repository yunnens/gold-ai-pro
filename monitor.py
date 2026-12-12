import os
import json
import urllib.request
import urllib.parse
from pathlib import Path
from datetime import datetime, timezone, timedelta

FRED = os.getenv("FRED_API_KEY", "")
TWELVE = os.getenv("TWELVE_DATA_API_KEY", "")

def fetch(url, params):
    query = urllib.parse.urlencode(params)
    with urllib.request.urlopen(
        url + "?" + query, timeout=20
    ) as response:
        return json.load(response)

def fred(series):
    try:
        result = fetch(
            "https://api.stlouisfed.org/fred/series/observations",
            {
                "series_id": series,
                "api_key": FRED,
                "file_type": "json",
                "sort_order": "desc",
                "limit": 30
            }
        )
        data = []
        for item in result["observations"]:
            if item["value"] != ".":
                data.append({
                    "value": float(item["value"]),
                    "date": item["date"]
                })
        if not data:
            return {"status": "Unavailable"}

        latest = data[0]
        latest["change"] = None
        latest["previous"] = None
        latest["previous_value"] = None

        if len(data) >= 2:
            latest["previous_value"] = data[1]["value"]
            latest["previous"] = data[1]["date"]
            latest["change"] = round(
                latest["value"] - data[1]["value"], 6
            )

        return latest

    except Exception as e:
        return {"status": type(e).__name__}

def gold():
    try:
        result = fetch(
            "https://api.twelvedata.com/time_series",
            {
                "symbol": "XAU/USD",
                "interval": "15min",
                "outputsize": 5,
                "apikey": TWELVE
            }
        )
        candle = result["values"][0]
        return {
            "price": float(candle["close"]),
            "datetime": candle["datetime"],
            "timezone": result.get("meta", {}).get(
                "exchange_timezone", "Unknown"
            ),
            "source": "Twelve Data"
        }
    except Exception as e:
        return {"status": type(e).__name__}

state = {
    "updated_myt": datetime.now(
        timezone(timedelta(hours=8))
    ).isoformat(),
    "gold": gold(),
    "macro": {
        "Brent": fred("DCOILBRENTEU"),
        "WTI": fred("DCOILWTICO"),
        "USD_Index": fred("DTWEXBGS"),
        "Real_Yield_10Y": fred("DFII10"),
        "Inflation_10Y": fred("T10YIE"),
        "Fed_Rate": fred("DFF"),
        "CPI": fred("CPIAUCSL"),
        "Core_PCE": fred("PCEPILFE")
    }
}

Path("data").mkdir(exist_ok=True)

Path("data/state.json").write_text(
    json.dumps(state, indent=2),
    encoding="utf-8"
)

print("Market data retrieval completed.")
print(json.dumps(state, indent=2))
