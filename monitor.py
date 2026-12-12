import os
import json
import math
import urllib.request
import urllib.parse
from pathlib import Path
from datetime import datetime, timezone, timedelta

FRED = os.getenv("FRED_API_KEY", "")
TWELVE = os.getenv("TWELVE_DATA_API_KEY", "")
MYT = timezone(timedelta(hours=8))

def fetch(url, params):
    query = urllib.parse.urlencode(params)
    with urllib.request.urlopen(
        url + "?" + query, timeout=20
    ) as response:
        result = json.load(response)

    if result.get("status") == "error":
        raise ValueError("API error")
    return result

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
                value = float(item["value"])
                if math.isfinite(value):
                    data.append({
                        "value": value,
                        "date": item["date"]
                    })

        if not data:
            return {"status": "Unavailable"}

        latest = dict(data[0])
        latest["change"] = None
        latest["previous"] = None
        latest["previous_value"] = None
        latest["history"] = data

        if len(data) >= 2:
            latest["previous_value"] = data[1]["value"]
            latest["previous"] = data[1]["date"]
            latest["change"] = round(
                latest["value"] - data[1]["value"], 6
            )

        return latest

    except Exception as e:
        return {"status": type(e).__name__}

def candles(interval, minutes):
    try:
        result = fetch(
            "https://api.twelvedata.com/time_series",
            {
                "symbol": "XAU/USD",
                "interval": interval,
                "outputsize": 100,
                "timezone": "UTC",
                "apikey": TWELVE
            }
        )

        now = datetime.now(timezone.utc)
        data = {}

        for c in result["values"]:
            try:
                t = datetime.fromisoformat(c["datetime"])
                if t.tzinfo is None:
                    t = t.replace(tzinfo=timezone.utc)

                end = t + timedelta(minutes=minutes)

                if end > now:
                    continue

                o = float(c["open"])
                h = float(c["high"])
                l = float(c["low"])
                p = float(c["close"])

                if not all(
                    math.isfinite(x) and x > 0
                    for x in [o, h, l, p]
                ):
                    continue

                if h < max(o, p) or l > min(o, p):
                    continue

                data[t.isoformat()] = {
                    "datetime": t.isoformat(),
                    "close_time": end.isoformat(),
                    "datetime_myt": t.astimezone(MYT).isoformat(),
                    "open": o,
                    "high": h,
                    "low": l,
                    "close": p
                }

            except (ValueError, KeyError, TypeError):
                continue

        rows = sorted(
            data.values(),
            key=lambda x: x["datetime"]
        )

        if len(rows) < 20:
            return {
                "status": "Insufficient candles",
                "count": len(rows)
            }

        last = rows[-1]
        end = datetime.fromisoformat(last["close_time"])
        age = (now - end).total_seconds() / 60

        return {
            "status": "OK",
            "timezone": "UTC",
            "count": len(rows),
            "age_minutes": round(age, 2),
            "fresh": 0 <= age <= minutes * 2,
            "values": rows
        }

    except Exception as e:
        return {"status": type(e).__name__}

def gold(m15):
    if m15.get("status") != "OK":
        return {"status": "Unavailable"}

    c = m15["values"][-1]

    return {
        "price": c["close"],
        "datetime": c["datetime"],
        "datetime_myt": c["datetime_myt"],
        "timezone": "UTC",
        "source": "Twelve Data",
        "fresh": m15["fresh"],
        "price_type": "Closed M15 candle"
    }

def macro_analysis(macro):
    score = 0
    valid = 0
    details = []
    today = datetime.now(MYT).date()

    rules = [
        ("USD_Index", 0.05, 7),
        ("Real_Yield_10Y", 0.02, 5),
        ("Fed_Rate", 0.05, 5)
    ]

    for name, threshold, max_age in rules:
        item = macro.get(name, {})
        change = item.get("change")

        try:
            age = (
                today - datetime.fromisoformat(
                    item["date"]
                ).date()
            ).days
        except Exception:
            age = 999

        if change is None or not 0 <= age <= max_age:
            details.append({
                "indicator": name,
                "status": "数据不足或过期"
            })
            continue

        valid += 1
        point = 0

        if change <= -threshold:
            point = 1
        elif change >= threshold:
            point = -1

        score += point

        details.append({
            "indicator": name,
            "change": change,
            "score": point,
            "age_days": age
        })

    if valid < 3:
        direction = "数据不足"
    elif score >= 2:
        direction = "偏多"
    elif score <= -2:
        direction = "偏空"
    else:
        direction = "中性或混合"

    return {
        "direction": direction,
        "score": score if valid == 3 else None,
        "valid": valid,
        "total": 3,
        "details": details,
        "method": "Heuristic score, not win probability"
    }

def technical(m15, m5):
    result = {
        "M15": "未验证",
        "M5": "未验证",
        "signal": "WAIT",
        "entry_zone": None,
        "SL": None,
        "TP": None
    }

    if not m15.get("fresh") or not m5.get("fresh"):
        result["reason"] = "行情过期或不足"
        return result

    a = m15["values"]
    b = m5["values"]

    last = a[-1]
    previous = a[-6:-1]

    resistance = max(c["high"] for c in previous)
    support = min(c["low"] for c in previous)

    result["support"] = support
    result["resistance"] = resistance

    bullish = (
        last["close"] > resistance
        and last["close"] > last["open"]
    )

    bearish = (
        last["close"] < support
        and last["close"] < last["open"]
    )

    if bullish:
        result["M15"] = "多头突破"
        level = resistance
    elif bearish:
        result["M15"] = "空头突破"
        level = support
    else:
        result["M15"] = "未确认突破"
        return result

    after = [
        c for c in b
        if c["datetime"] >= last["close_time"]
    ]

    if not after:
        result["M5"] = "等待突破后回踩"
        return result

    c = after[-1]
    tolerance = level * 0.0005

    if bullish:
        retest = (
            level - tolerance <= c["low"]
            <= level + tolerance
            and c["close"] > level
            and c["close"] > c["open"]
        )
    else:
        retest = (
            level - tolerance <= c["high"]
            <= level + tolerance
            and c["close"] < level
            and c["close"] < c["open"]
        )

    result["M5"] = (
        "回踩条件满足" if retest else "等待回踩"
    )

    if retest:
        result["technical_candidate"] = (
            "BUY WATCH" if bullish else "SELL WATCH"
        )
        result["reference_level"] = round(level, 2)

    return result

macro = {
    "Brent": fred("DCOILBRENTEU"),
    "WTI": fred("DCOILWTICO"),
    "USD_Index": fred("DTWEXBGS"),
    "Real_Yield_10Y": fred("DFII10"),
    "Inflation_10Y": fred("T10YIE"),
    "Fed_Rate": fred("DFF"),
    "CPI": fred("CPIAUCSL"),
    "Core_PCE": fred("PCEPILFE")
}

m15 = candles("15min", 15)
m5 = candles("5min", 5)

state = {
    "version": "2.0",
    "updated_myt": datetime.now(MYT).isoformat(),
    "gold": gold(m15),
    "macro": macro,
    "macro_analysis": macro_analysis(macro),
    "technical": technical(m15, m5),
    "candles": {
        "M15": m15,
        "M5": m5
    }
}

Path("data").mkdir(exist_ok=True)

Path("data/state.json").write_text(
    json.dumps(state, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("GOLD AI PRO V2.0")
print("Market data retrieval completed.")
print(json.dumps(state, indent=2, ensure_ascii=False))
