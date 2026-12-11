#!/usr/bin/env python3
"""Collect a rolling seven-day Open-Meteo daily series for Anxi and Wuyishan.

Values come from Open-Meteo's forecast API (including its archived recent
forecast values); they are model-derived daily values, not weather-station
observations. The script keeps raw JSON responses and upserts by date/region.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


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
    {"region": "anxi", "region_name": "福建省泉州市安溪县", "latitude": 25.0636, "longitude": 118.2068},
    {"region": "wuyishan", "region_name": "福建省南平市武夷山市", "latitude": 27.7566, "longitude": 118.0353},
)
FIELDS = (
    "date",
    "region",
    "region_name",
    "latitude",
    "longitude",
    "timezone",
    "weather_code",
    "temperature_max_c",
    "temperature_min_c",
    "precipitation_mm",
    "rain_mm",
    "precipitation_hours",
    "wind_speed_max_kmh",
    "wind_gusts_max_kmh",
    "shortwave_radiation_mj_m2",
    "et0_mm",
    "source",
    "data_type",
    "collected_at_utc",
    "source_url",
)


def fetch_location(location: dict, as_of: date) -> tuple[list[dict], dict, str]:
    query = urlencode(
        {
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "daily": ",".join(DAILY_FIELDS),
            "timezone": "Asia/Shanghai",
            "past_days": 6,
            "forecast_days": 1,
        }
    )
    url = f"{API}?{query}"
    request = Request(url, headers={"User-Agent": "TeaChainDataCollector/1.0 (course project)"})
    with urlopen(request, timeout=45) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(f"Open-Meteo error for {location['region']}: {payload.get('reason')}")

    daily = payload.get("daily") or {}
    dates = daily.get("time") or []
    if not dates:
        raise RuntimeError(f"No daily dates returned for {location['region']}")
    selected = [i for i, value in enumerate(dates) if value <= as_of.isoformat()]
    selected = selected[-7:]
    if len(selected) != 7:
        raise RuntimeError(f"Expected seven dates for {location['region']}; received {len(selected)}")

    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    records = []
    key_map = {
        "weather_code": "weather_code",
        "temperature_2m_max": "temperature_max_c",
        "temperature_2m_min": "temperature_min_c",
        "precipitation_sum": "precipitation_mm",
        "rain_sum": "rain_mm",
        "precipitation_hours": "precipitation_hours",
        "wind_speed_10m_max": "wind_speed_max_kmh",
        "wind_gusts_10m_max": "wind_gusts_max_kmh",
        "shortwave_radiation_sum": "shortwave_radiation_mj_m2",
        "et0_fao_evapotranspiration": "et0_mm",
    }
    for index in selected:
        row = {
            "date": dates[index],
            "region": location["region"],
            "region_name": location["region_name"],
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "timezone": payload.get("timezone", "Asia/Shanghai"),
            "source": "Open-Meteo Forecast API",
            "data_type": "模型日值（含近期归档预报值，非气象站实测）",
            "collected_at_utc": fetched_at,
            "source_url": url,
        }
        for api_key, output_key in key_map.items():
            values = daily.get(api_key) or []
            row[output_key] = values[index] if index < len(values) else ""
        records.append(row)
    return records, payload, url


def write_upsert(new_records: list[dict]) -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[tuple[str, str], dict] = {}
    if OUTPUT.exists():
        with OUTPUT.open("r", newline="", encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                existing[(row.get("region", ""), row.get("date", ""))] = row
    for row in new_records:
        existing[(row["region"], row["date"])] = row
    rows = sorted(existing.values(), key=lambda row: (row.get("date", ""), row.get("region", "")))
    with OUTPUT.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today(), help="Include records through this local date (YYYY-MM-DD)")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    all_records: list[dict] = []
    for location in LOCATIONS:
        records, payload, source_url = fetch_location(location, args.as_of)
        all_records.extend(records)
        raw_path = RAW_DIR / f"{args.as_of.isoformat()}_{location['region']}.json"
        raw_path.write_text(
            json.dumps(
                {"source_url": source_url, "collected_at_utc": records[0]["collected_at_utc"], "response": payload},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"{location['region']}: {records[0]['date']}..{records[-1]['date']} ({len(records)} days)")

    write_upsert(all_records)
    print(f"updated: {OUTPUT} (+{len(all_records)} location-day rows)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"weather collection failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
