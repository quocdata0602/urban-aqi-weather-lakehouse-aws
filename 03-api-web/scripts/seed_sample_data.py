"""Seed sample CURRENT and HISTORY_24H items into DynamoDB table `aqi_city`."""

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import math

VN_TZ = timezone(timedelta(hours=7))

CITY_SEEDS = [
    {
        "city": "hanoi",
        "lat": 21.0285,
        "lon": 105.8542,
        "station_id": "1583",
        "station_name": "Hanoi US Embassy, Vietnam",
        "base_aqi": 156,
        "pm10_aqi": 72,
        "o3_aqi": 28.4,
        "no2_aqi": 19.6,
        "so2_aqi": None,  # Intentional null to test null-safe UI
        "co_aqi": 8.1,
        "temp": 22.8,
        "humidity": 72,
        "wind_speed": 8.4,
        "wind_dir": 45,
        "precip": 0.0,
        "pressure": 1016.2,
    },
    {
        "city": "hochiminh",
        "lat": 10.8231,
        "lon": 106.6297,
        "station_id": "8688",
        "station_name": "Ho Chi Minh City US Consulate, Vietnam",
        "base_aqi": 88,
        "pm10_aqi": 44,
        "o3_aqi": 21.0,
        "no2_aqi": 14.5,
        "so2_aqi": 4.2,
        "co_aqi": 6.0,
        "temp": 31.6,
        "humidity": 65,
        "wind_speed": 11.2,
        "wind_dir": 140,
        "precip": 0.0,
        "pressure": 1009.4,
    },
    {
        "city": "danang",
        "lat": 16.0544,
        "lon": 108.2022,
        "station_id": "12401",
        "station_name": "Da Nang Urban Monitoring Station",
        "base_aqi": 38,
        "pm10_aqi": 22,
        "o3_aqi": 16.2,
        "no2_aqi": 7.8,
        "so2_aqi": None,
        "co_aqi": 3.1,
        "temp": 26.4,
        "humidity": 76,
        "wind_speed": 14.8,
        "wind_dir": 95,
        "precip": 0.2,
        "pressure": 1012.8,
    },
    {
        "city": "haiphong",
        "lat": 20.8449,
        "lon": 106.6881,
        "station_id": "13102",
        "station_name": "Hai Phong Port Air Station",
        "base_aqi": 114,
        "pm10_aqi": None,  # Intentional null to test null-safe UI
        "o3_aqi": 24.1,
        "no2_aqi": 16.3,
        "so2_aqi": 5.9,
        "co_aqi": 6.8,
        "temp": 23.1,
        "humidity": 78,
        "wind_speed": 10.5,
        "wind_dir": 60,
        "precip": 0.0,
        "pressure": 1015.7,
    },
    {
        "city": "cantho",
        "lat": 10.0452,
        "lon": 105.7469,
        "station_id": "14205",
        "station_name": "Can Tho Mekong Delta Station",
        "base_aqi": 45,
        "pm25_null": True,  # Intentional null pm25_aqi while overall aqi is present
        "pm10_aqi": 29,
        "o3_aqi": 14.0,
        "no2_aqi": 6.4,
        "so2_aqi": None,
        "co_aqi": None,
        "temp": 30.2,
        "humidity": 74,
        "wind_speed": 9.1,
        "wind_dir": 180,
        "precip": 0.4,
        "pressure": 1010.1,
    },
]


def to_ddb_value(value):
    if value is None or isinstance(value, (bool, str, Decimal)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_ddb_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_ddb_value(v) for v in value]
    return value


def build_city_items(seed: dict, now_hour: datetime) -> tuple[dict, dict]:
    """Build CURRENT and HISTORY_24H items matching TV2 transform schema."""
    now_iso = now_hour.isoformat()
    updated_iso = datetime.now(VN_TZ).isoformat(timespec="seconds")

    history_items = []
    for offset in range(23, -1, -1):
        ts_dt = now_hour - timedelta(hours=offset)
        ts_iso = ts_dt.isoformat()
        # Smooth diurnal curve for realistic 24h chart
        wave = math.sin((23 - offset) / 3.8) * 14
        aqi_val = max(12, round(seed["base_aqi"] + wave))
        pm25_val = None if seed.get("pm25_null") else aqi_val
        pm10_val = None if seed["pm10_aqi"] is None else max(8, round(seed["pm10_aqi"] + wave * 0.4))
        temp_val = round(seed["temp"] + math.sin((ts_dt.hour - 9) / 3.8) * 2.5, 1)
        hum_val = max(35, min(98, round(seed["humidity"] - math.sin((ts_dt.hour - 9) / 3.8) * 7)))

        history_items.append(
            {
                "timestamp": ts_iso,
                "aqi_time": ts_iso,
                "aqi": aqi_val,
                "pm25_aqi": pm25_val,
                "pm10_aqi": pm10_val,
                "temperature_2m": temp_val,
                "relative_humidity_2m": hum_val,
                "wind_speed_10m": seed["wind_speed"],
                "precipitation": seed["precip"],
            }
        )

    latest = history_items[-1]
    current_item = {
        "city": seed["city"],
        "type": "CURRENT",
        "date": now_hour.strftime("%Y-%m-%d"),
        "timestamp": now_iso,
        "aqi_time": now_iso,
        "weather_time": now_iso,
        "station_id": seed["station_id"],
        "station_name": seed["station_name"],
        "lat": seed["lat"],
        "lon": seed["lon"],
        "source": "aqicn+open-meteo",
        "aqi": latest["aqi"],
        "pm25_aqi": latest["pm25_aqi"],
        "pm10_aqi": latest["pm10_aqi"],
        "o3_aqi": seed["o3_aqi"],
        "no2_aqi": seed["no2_aqi"],
        "so2_aqi": seed["so2_aqi"],
        "co_aqi": seed["co_aqi"],
        "temperature_2m": latest["temperature_2m"],
        "relative_humidity_2m": latest["relative_humidity_2m"],
        "wind_speed_10m": seed["wind_speed"],
        "wind_direction_10m": seed["wind_dir"],
        "precipitation": seed["precip"],
        "surface_pressure": seed["pressure"],
        "updated_at": updated_iso,
    }

    history_item = {
        "city": seed["city"],
        "type": "HISTORY_24H",
        "updated_at": updated_iso,
        "items": history_items,
    }

    return current_item, history_item


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed sample AQI & Weather items into DynamoDB.")
    parser.add_argument("--table", default="aqi_city", help="DynamoDB table name (default: aqi_city)")
    parser.add_argument("--region", default="ap-southeast-2", help="AWS region (default: ap-southeast-2)")
    parser.add_argument("--profile", default=None, help="Optional AWS CLI profile name")
    parser.add_argument("--dry-run", action="store_true", help="Print summary without writing to AWS")
    args = parser.parse_args()

    now_hour = datetime.now(VN_TZ).replace(minute=0, second=0, microsecond=0)
    all_items = []
    for seed in CITY_SEEDS:
        cur, hist = build_city_items(seed, now_hour)
        all_items.append(cur)
        all_items.append(hist)

    if args.dry_run:
        summary = [
            {
                "city": item["city"],
                "type": item["type"],
                "aqi": item.get("aqi"),
                "pm25_aqi": item.get("pm25_aqi"),
                "so2_aqi": item.get("so2_aqi"),
                "history_count": len(item["items"]) if "items" in item else None,
            }
            for item in all_items
        ]
        print(json.dumps({"table": args.table, "region": args.region, "total_items": len(all_items), "items": summary}, ensure_ascii=False, indent=2))
        return 0

    import boto3

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    table = session.resource("dynamodb").Table(args.table)

    with table.batch_writer() as batch:
        for item in all_items:
            batch.put_item(Item=to_ddb_value(item))

    print(f"Seed thanh cong {len(all_items)} items (5 CURRENT + 5 HISTORY_24H) vao bang '{args.table}' ({args.region}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
