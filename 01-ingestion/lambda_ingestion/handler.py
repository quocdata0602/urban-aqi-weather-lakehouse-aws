import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
import boto3

ssm_client = boto3.client("ssm")
sqs_client = boto3.client("sqs")

SSM_PARAM_NAME = os.environ["SSM_API_KEY_PARAM"]
SQS_QUEUE_URL = os.environ["SQS_QUEUE_URL"]

VN_TZ = timezone(timedelta(hours=7))

CITIES = [
    {"city": "hanoi", "lat": 21.0285, "lon": 105.8542},
    {"city": "hochiminh", "lat": 10.8231, "lon": 106.6297},
    {"city": "danang", "lat": 16.0544, "lon": 108.2022},
    {"city": "haiphong", "lat": 20.8449, "lon": 106.6881},
    {"city": "cantho", "lat": 10.0452, "lon": 105.7469},
]

_cached_api_key = None


def get_api_key() -> str:
    global _cached_api_key
    if _cached_api_key is None:
        resp = ssm_client.get_parameter(Name=SSM_PARAM_NAME, WithDecryption=True)
        _cached_api_key = resp["Parameter"]["Value"]
    return _cached_api_key


def http_get_json(url: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "urban-aqi-lakehouse/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_aqicn(lat: float, lon: float, token: str) -> dict:
    url = f"https://api.waqi.info/feed/geo:{lat};{lon}/?token={urllib.parse.quote(token)}"
    payload = http_get_json(url)
    if payload.get("status") != "ok":
        raise RuntimeError(f"AQICN error: {payload.get('data')}")

    data = payload["data"]
    iaqi = data.get("iaqi", {})

    def val(key):
        v = iaqi.get(key, {}).get("v")
        return float(v) if isinstance(v, (int, float)) else None

    raw_aqi = data.get("aqi")
    return {
        "station_id": str(data.get("idx", "")),
        "station_name": data.get("city", {}).get("name"),
        "aqi": int(raw_aqi) if isinstance(raw_aqi, (int, float)) else None,
        "pm25": val("pm25"),
        "pm10": val("pm10"),
        "o3": val("o3"),
        "no2": val("no2"),
        "so2": val("so2"),
        "co": val("co"),
        "aqi_time": data.get("time", {}).get("iso"),
    }


def fetch_open_meteo(lat: float, lon: float) -> dict:
    params = urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "current": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "wind_speed_10m",
            "wind_direction_10m",
            "precipitation",
            "surface_pressure",
        ]),
        "timezone": "Asia/Ho_Chi_Minh",
    })
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    payload = http_get_json(url)
    cur = payload.get("current", {})
    return {
        "temperature_2m": cur.get("temperature_2m"),
        "relative_humidity_2m": cur.get("relative_humidity_2m"),
        "wind_speed_10m": cur.get("wind_speed_10m"),
        "wind_direction_10m": cur.get("wind_direction_10m"),
        "precipitation": cur.get("precipitation"),
        "surface_pressure": cur.get("surface_pressure"),
        "weather_time": cur.get("time"),
    }


def lambda_handler(event, context):
    token = get_api_key()
    now_vn = datetime.now(VN_TZ).replace(minute=0, second=0, microsecond=0)
    results = {"success": [], "failed": []}

    for item in CITIES:
        city = item["city"]
        try:
            aqi_data = fetch_aqicn(item["lat"], item["lon"], token)
            weather_data = fetch_open_meteo(item["lat"], item["lon"])

            message = {
                "city": city,
                "lat": item["lat"],
                "lon": item["lon"],
                "timestamp": now_vn.isoformat(),
                "partition": {
                    "year": now_vn.strftime("%Y"),
                    "month": now_vn.strftime("%m"),
                    "day": now_vn.strftime("%d"),
                    "file_id": now_vn.strftime("%Y%m%d%H"),
                },
                "aqi_data": aqi_data,
                "weather_data": weather_data,
                "source": "aqicn+open-meteo",
            }

            sqs_client.send_message(
                QueueUrl=SQS_QUEUE_URL,
                MessageBody=json.dumps(message, ensure_ascii=False),
            )
            results["success"].append(city)
        except Exception as e:
            print(f"[ERROR] City={city}: {e}")
            results["failed"].append({"city": city, "error": str(e)})

    print(f"Ingestion summary: {json.dumps(results, ensure_ascii=False)}")
    if len(results["failed"]) == len(CITIES):
        raise RuntimeError(f"All 5 cities failed: {results['failed']}")

    return {"statusCode": 200, "body": results}