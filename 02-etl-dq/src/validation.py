import argparse
import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path


CITIES = {"hanoi", "hochiminh", "danang", "haiphong", "cantho"}


def validate_message(message):
    errors = []

    if not isinstance(message, dict):
        return ["Message phai la JSON object."]

    def number(data, field, label, minimum=None, maximum=None,
               required=True):
        value = data.get(field)

        if value is None and not required:
            return

        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            errors.append(f"{label}: phai la so huu han.")
            return

        if minimum is not None and value < minimum:
            errors.append(f"{label}: phai >= {minimum}.")

        if maximum is not None and value > maximum:
            errors.append(f"{label}: phai <= {maximum}.")

    def parse_time(value, label, allow_local=False):
        try:
            if not isinstance(value, str) or not value.strip():
                raise ValueError

            parsed = datetime.fromisoformat(value)

            if parsed.tzinfo is None:
                if not allow_local:
                    raise ValueError
                # Hai xac nhan weather_time la gio Viet Nam.
                from datetime import timezone
                parsed = parsed.replace(
                    tzinfo=timezone(timedelta(hours=7))
                )

            if parsed.utcoffset() != timedelta(hours=7):
                raise ValueError

            return parsed
        except (ValueError, TypeError):
            errors.append(f"{label}: thoi gian UTC+7 khong hop le.")
            return None

    if message.get("city") not in CITIES:
        errors.append("city: khong nam trong 5 thanh pho cua project.")

    number(message, "lat", "lat", -90, 90)
    number(message, "lon", "lon", -180, 180)

    timestamp = parse_time(message.get("timestamp"), "timestamp")

    if message.get("source") != "aqicn+open-meteo":
        errors.append("source: phai la aqicn+open-meteo.")

    aqi = message.get("aqi_data")
    if not isinstance(aqi, dict):
        errors.append("aqi_data: thieu hoac khong phai object.")
    else:
        for field in ("station_id", "station_name"):
            value = aqi.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"aqi_data.{field}: thieu hoac sai kieu.")

        number(aqi, "aqi", "aqi_data.aqi", minimum=0)
        number(aqi, "pm25", "aqi_data.pm25", minimum=0, required=False)

        # Cac chat nay la AQI thanh phan, khong phai nong do.
        # Cho phep thieu/null neu tram khong cung cap.
        for field in ("pm10", "o3", "no2", "so2", "co"):
            number(
                aqi, field, f"aqi_data.{field}",
                minimum=0, required=False
            )

        parse_time(aqi.get("aqi_time"), "aqi_data.aqi_time")

    weather = message.get("weather_data")
    if not isinstance(weather, dict):
        errors.append("weather_data: thieu hoac khong phai object.")
    else:
        number(weather, "temperature_2m", "temperature_2m")
        number(weather, "relative_humidity_2m",
               "relative_humidity_2m", 0, 100)
        number(weather, "wind_speed_10m", "wind_speed_10m", minimum=0)
        number(weather, "wind_direction_10m",
               "wind_direction_10m", 0, 360)
        number(weather, "precipitation", "precipitation", minimum=0)
        number(weather, "surface_pressure",
               "surface_pressure", minimum=0)

        parse_time(
            weather.get("weather_time"),
            "weather_data.weather_time",
            allow_local=True,
        )

    partition = message.get("partition")
    if not isinstance(partition, dict):
        errors.append("partition: thieu hoac khong phai object.")
    elif timestamp is not None:
        expected = {
            "year": timestamp.strftime("%Y"),
            "month": timestamp.strftime("%m"),
            "day": timestamp.strftime("%d"),
            "file_id": timestamp.strftime("%Y%m%d%H"),
        }
        for field, value in expected.items():
            if partition.get(field) != value:
                errors.append(f"partition.{field}: phai la {value}.")

    return errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    args = parser.parse_args()

    try:
        with Path(args.file).open(encoding="utf-8-sig") as file:
            message = json.load(file)
        errors = validate_message(message)
    except (OSError, ValueError) as exc:
        print(f"Khong doc duoc JSON: {exc}")
        return 1

    print(json.dumps({
        "status": "FAIL" if errors else "PASS",
        "errors": errors,
    }, ensure_ascii=False, indent=2))

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())