#!/usr/bin/env python3
"""采集安溪、武夷山最近 7 天的 Open-Meteo 日值，写入 data/source/b/weather_daily.csv。

数据说明：Open-Meteo Forecast API 返回的是模型日值（含近期归档预报值），
不是气象站实测。脚本保留原始 JSON，按 date+region 去重后覆盖 CSV。
"""

from __future__ import annotations

import csv
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "source" / "b" / "weather_daily.csv"
RAW_DIR = ROOT / "data" / "raw" / "weather"
API = "https://api.open-meteo.com/v1/forecast"
DAILY_FIELDS = (
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "rain_sum",
    "precipitation_hours",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "shortwave_radiation_sum",
    "et0_fao_evapotranspiration",
)
LOCATIONS = (
    {"region": "anxi", "region_name": "福建省泉州市安溪县",
     "latitude": 25.0636, "longitude": 118.2068},
    {"region": "wuyishan", "region_name": "福建省南平市武夷山市",
     "latitude": 27.7566, "longitude": 118.0353},
)
FIELDS = (
    "date", "region", "region_name", "latitude", "longitude", "timezone",
    "weather_code", "temperature_max_c", "temperature_min_c", "precipitation_mm",
    "rain_mm", "precipitation_hours", "wind_speed_max_kmh", "wind_gusts_max_kmh",
    "shortwave_radiation_mj_m2", "et0_mm", "source", "data_type",
    "collected_at_utc", "source_url",
)


def fetch(location: dict) -> dict:
    params = {
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "daily": ",".join(DAILY_FIELDS),
        "timezone": "Asia/Shanghai",
        "past_days": 6,
        "forecast_days": 1,
    }
    url = API + "?" + urllib.parse.urlencode(params, safe=",")
    with urllib.request.urlopen(url, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    payload["_url"] = url
    return payload


def main() -> None:
    collected = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for location in LOCATIONS:
        payload = fetch(location)
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        raw_path = RAW_DIR / ("%s_%s.json" % (payload["daily"]["time"][-1], location["region"]))
        raw_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        daily = payload["daily"]
        for idx, day in enumerate(daily["time"]):
            rows.append({
                "date": day,
                "region": location["region"],
                "region_name": location["region_name"],
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                "timezone": "Asia/Shanghai",
                "weather_code": daily["weather_code"][idx],
                "temperature_max_c": daily["temperature_2m_max"][idx],
                "temperature_min_c": daily["temperature_2m_min"][idx],
                "precipitation_mm": daily["precipitation_sum"][idx],
                "rain_mm": daily["rain_sum"][idx],
                "precipitation_hours": daily["precipitation_hours"][idx],
                "wind_speed_max_kmh": daily["wind_speed_10m_max"][idx],
                "wind_gusts_max_kmh": daily["wind_gusts_10m_max"][idx],
                "shortwave_radiation_mj_m2": daily["shortwave_radiation_sum"][idx],
                "et0_mm": daily["et0_fao_evapotranspiration"][idx],
                "source": "Open-Meteo Forecast API",
                "data_type": "模型日值（含近期归档预报值，非气象站实测）",
                "collected_at_utc": collected,
                "source_url": payload["_url"],
            })

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print("wrote", OUTPUT, len(rows), "rows")


if __name__ == "__main__":
    main()