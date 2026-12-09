"""Query Lambda for Public AQI & Weather REST API (Member 3 - ap-southeast-2)."""

from decimal import Decimal
import json
import math
import os
import time
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key

TABLE_NAME = os.environ.get("TABLE_NAME", "aqi_city")
CORS_ALLOW_ORIGIN = os.environ.get("CORS_ALLOW_ORIGIN", "*")

ALLOWED_CITIES = ("hanoi", "hochiminh", "danang", "haiphong", "cantho")

CITY_METADATA = {
    "hanoi": {"city_name": "Hà Nội", "lat": 21.0285, "lon": 105.8542},
    "hochiminh": {"city_name": "TP. Hồ Chí Minh", "lat": 10.8231, "lon": 106.6297},
    "danang": {"city_name": "Đà Nẵng", "lat": 16.0544, "lon": 108.2022},
    "haiphong": {"city_name": "Hải Phòng", "lat": 20.8449, "lon": 106.6881},
    "cantho": {"city_name": "Cần Thơ", "lat": 10.0452, "lon": 105.7469},
}

POLLUTANT_FIELDS = (
    "pm25_aqi",
    "pm10_aqi",
    "o3_aqi",
    "no2_aqi",
    "so2_aqi",
    "co_aqi",
)

WEATHER_FIELDS = (
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "wind_direction_10m",
    "precipitation",
    "surface_pressure",
)

_dynamodb_resource = None


def _get_dynamodb_resource():
    """Lazily initialize boto3 DynamoDB resource so unit tests need no AWS config."""
    global _dynamodb_resource
    if _dynamodb_resource is None:
        _dynamodb_resource = boto3.resource("dynamodb")
    return _dynamodb_resource


def classify_aqi_us_epa(aqi_value: Any) -> dict[str, str]:
    """Classify AQI into the 6 standard US EPA categories with Vietnamese labels & advice."""
    if aqi_value is None or isinstance(aqi_value, bool):
        return {
            "level": "unknown",
            "label_en": "Unknown",
            "label_vi": "Chưa có dữ liệu",
            "color": "#9CA3AF",
            "text_color": "#111827",
            "advice": "Chưa có dữ liệu quan trắc hợp lệ cho khu vực này.",
        }

    try:
        numeric = float(aqi_value)
    except (TypeError, ValueError):
        return {
            "level": "unknown",
            "label_en": "Unknown",
            "label_vi": "Chưa có dữ liệu",
            "color": "#9CA3AF",
            "text_color": "#111827",
            "advice": "Chưa có dữ liệu quan trắc hợp lệ cho khu vực này.",
        }

    if not math.isfinite(numeric) or numeric < 0:
        return {
            "level": "unknown",
            "label_en": "Unknown",
            "label_vi": "Chưa có dữ liệu",
            "color": "#9CA3AF",
            "text_color": "#111827",
            "advice": "Chưa có dữ liệu quan trắc hợp lệ cho khu vực này.",
        }

    if numeric <= 50:
        return {
            "level": "good",
            "label_en": "Good",
            "label_vi": "Tốt",
            "color": "#00E400",
            "text_color": "#111827",
            "advice": "Chất lượng không khí tốt. Phù hợp cho mọi hoạt động ngoài trời.",
        }
    if numeric <= 100:
        return {
            "level": "moderate",
            "label_en": "Moderate",
            "label_vi": "Trung bình",
            "color": "#FFFF00",
            "text_color": "#111827",
            "advice": "Chất lượng không khí chấp nhận được. Nhóm nhạy cảm nên hạn chế vận động mạnh lâu ngoài trời.",
        }
    if numeric <= 150:
        return {
            "level": "unhealthy_sensitive",
            "label_en": "Unhealthy for Sensitive Groups",
            "label_vi": "Kém",
            "color": "#FF7E00",
            "text_color": "#111827",
            "advice": "Trẻ em, người cao tuổi và người mắc bệnh hô hấp/tim mạch nên giảm hoạt động ngoài trời.",
        }
    if numeric <= 200:
        return {
            "level": "unhealthy",
            "label_en": "Unhealthy",
            "label_vi": "Xấu",
            "color": "#FF0000",
            "text_color": "#FFFFFF",
            "advice": "Mọi người nên hạn chế ra ngoài kéo dài và đeo khẩu trang chống bụi mịn PM2.5.",
        }
    if numeric <= 300:
        return {
            "level": "very_unhealthy",
            "label_en": "Very Unhealthy",
            "label_vi": "Rất xấu",
            "color": "#8F3F97",
            "text_color": "#FFFFFF",
            "advice": "Cảnh báo sức khỏe nghiêm trọng. Hạn chế tối đa ra ngoài và đóng kín cửa sổ.",
        }
    return {
        "level": "hazardous",
        "label_en": "Hazardous",
        "label_vi": "Nguy hại",
        "color": "#7E0023",
        "text_color": "#FFFFFF",
        "advice": "Tình trạng khẩn cấp về không khí. Ở trong nhà, bật máy lọc không khí và tránh mọi hoạt động ngoài trời.",
    }


def to_json_safe(obj: Any) -> Any:
    """Recursively convert DynamoDB Decimal values to int or float for JSON output."""
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, Decimal):
        if obj == obj.to_integral_value():
            return int(obj)
        return float(obj)
    if isinstance(obj, dict):
        return {k: to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_json_safe(v) for v in obj]
    return obj


def normalize_current_item(raw_item: dict[str, Any]) -> dict[str, Any]:
    """Normalize a CURRENT DynamoDB item with null-safe pollutants and US EPA metadata."""
    clean = to_json_safe(raw_item)
    city = clean.get("city", "")
    meta = CITY_METADATA.get(city, {})

    normalized = dict(clean)
    normalized["city_name"] = meta.get("city_name", city)

    for field in POLLUTANT_FIELDS:
        normalized.setdefault(field, None)

    for field in WEATHER_FIELDS:
        normalized.setdefault(field, None)

    normalized["epa"] = classify_aqi_us_epa(normalized.get("aqi"))
    return normalized


def normalize_history_items(raw_items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Sort ascending by timestamp, trim to 24h, ensure null-safe fields and EPA badge."""
    if not raw_items:
        return []

    by_ts: dict[str, dict[str, Any]] = {}
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        clean = to_json_safe(entry)
        ts = clean.get("timestamp")
        if not ts:
            continue
        clean.setdefault("pm25_aqi", None)
        clean.setdefault("pm10_aqi", None)
        clean.setdefault("temperature_2m", None)
        clean.setdefault("relative_humidity_2m", None)
        clean.setdefault("wind_speed_10m", None)
        clean.setdefault("precipitation", None)
        clean["epa"] = classify_aqi_us_epa(clean.get("aqi"))
        by_ts[str(ts)] = clean

    return sorted(by_ts.values(), key=lambda x: str(x["timestamp"]))[-24:]


def _cors_headers() -> dict[str, str]:
    origin = os.environ.get("CORS_ALLOW_ORIGIN", CORS_ALLOW_ORIGIN)
    return {
        "Content-Type": "application/json; charset=utf-8",
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET,OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type",
    }


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": _cors_headers(),
        "body": json.dumps(body, ensure_ascii=False),
    }


def _extract_http_method(event: dict[str, Any]) -> str:
    if "httpMethod" in event and event["httpMethod"]:
        return str(event["httpMethod"]).upper()
    rc_http = event.get("requestContext", {}).get("http", {})
    if "method" in rc_http and rc_http["method"]:
        return str(rc_http["method"]).upper()
    return "GET"


def _fetch_all_cities(ddb, table_name: str) -> list[dict[str, Any]]:
    keys = [{"city": city, "type": "CURRENT"} for city in ALLOWED_CITIES]
    request_items = {table_name: {"Keys": keys}}
    collected: dict[str, dict[str, Any]] = {}

    for _ in range(3):
        resp = ddb.batch_get_item(RequestItems=request_items)
        for item in resp.get("Responses", {}).get(table_name, []):
            city = item.get("city")
            if city:
                collected[city] = normalize_current_item(item)
        unprocessed = resp.get("UnprocessedKeys", {})
        if not unprocessed or table_name not in unprocessed:
            break
        request_items = unprocessed

    return [collected[c] for c in ALLOWED_CITIES if c in collected]


def lambda_handler(event: dict[str, Any], context: Any, dynamodb_resource: Any = None) -> dict[str, Any]:
    """Handle GET /aqi?city=<city|all> and OPTIONS preflight for REST/HTTP API Gateway."""
    start = time.perf_counter()
    event = event or {}

    if _extract_http_method(event) == "OPTIONS":
        return _response(200, {"message": "OK"})

    params = event.get("queryStringParameters") or {}
    raw_city = params.get("city")
    city = raw_city.strip().lower() if isinstance(raw_city, str) and raw_city.strip() else "all"

    table_name = os.environ.get("TABLE_NAME", TABLE_NAME)
    ddb = dynamodb_resource if dynamodb_resource is not None else _get_dynamodb_resource()

    if city == "all":
        cities_data = _fetch_all_cities(ddb, table_name)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return _response(
            200,
            {
                "cities": cities_data,
                "count": len(cities_data),
                "latency_ms": latency_ms,
            },
        )

    if city not in ALLOWED_CITIES:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return _response(
            400,
            {
                "error": f"Tham số city '{raw_city}' không hợp lệ.",
                "allowed_cities": list(ALLOWED_CITIES),
                "latency_ms": latency_ms,
            },
        )

    table = ddb.Table(table_name)
    query_resp = table.query(KeyConditionExpression=Key("city").eq(city))
    items = query_resp.get("Items", [])

    current_raw = None
    history_raw = None
    for item in items:
        item_type = item.get("type")
        if item_type == "CURRENT":
            current_raw = item
        elif item_type == "HISTORY_24H":
            history_raw = item

    if current_raw is None:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return _response(
            404,
            {
                "error": f"Chưa có dữ liệu CURRENT cho thành phố '{city}'.",
                "city": city,
                "latency_ms": latency_ms,
            },
        )

    current = normalize_current_item(current_raw)
    history_24h = normalize_history_items(history_raw.get("items") if history_raw else [])
    updated_at = current.get("updated_at") or (
        to_json_safe(history_raw.get("updated_at")) if history_raw else None
    )

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    return _response(
        200,
        {
            "city": city,
            "city_name": CITY_METADATA[city]["city_name"],
            "current": current,
            "history_24h": history_24h,
            "updated_at": updated_at,
            "latency_ms": latency_ms,
        },
    )
