import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from validation import validate_message


VN_TIMEZONE = timezone(timedelta(hours=7))


def normalize_time(value, assume_local=False):
    parsed = datetime.fromisoformat(value)

    if parsed.tzinfo is None:
        if not assume_local:
            raise ValueError("Thoi gian phai co timezone.")
        parsed = parsed.replace(tzinfo=VN_TIMEZONE)

    return parsed.astimezone(VN_TIMEZONE).isoformat()


def transform_message(message):
    errors = validate_message(message)
    if errors:
        raise ValueError("; ".join(errors))

    aqi = message["aqi_data"]
    weather = message["weather_data"]
    timestamp = normalize_time(message["timestamp"])

    row = {
        "city": message["city"],
        "date": timestamp[:10],
        "timestamp": timestamp,
        "lat": float(message["lat"]),
        "lon": float(message["lon"]),
        "station_id": aqi["station_id"],
        "station_name": aqi["station_name"],
        "aqi": float(aqi["aqi"]),
        "aqi_time": normalize_time(aqi["aqi_time"]),
        "weather_time": normalize_time(
            weather["weather_time"], assume_local=True
        ),
        "source": message["source"],
    }

    # AQICN cung cap AQI thanh phan, khong phai nong do.
    for pollutant in ("pm25", "pm10", "o3", "no2", "so2", "co"):
        value = aqi.get(pollutant)
        row[f"{pollutant}_aqi"] = (
            float(value) if value is not None else None
        )

    for field in (
        "temperature_2m",
        "relative_humidity_2m",
        "wind_speed_10m",
        "wind_direction_10m",
        "precipitation",
        "surface_pressure",
    ):
        row[field] = float(weather[field])

    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    args = parser.parse_args()

    try:
        with Path(args.file).open(encoding="utf-8-sig") as file:
            message = json.load(file)

        row = transform_message(message)
        print(json.dumps(
            row, ensure_ascii=False, indent=2, allow_nan=False
        ))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Chuyen doi that bai: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())