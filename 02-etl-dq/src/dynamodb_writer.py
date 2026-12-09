import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError


dynamodb = boto3.resource("dynamodb")
VN = timezone(timedelta(hours=7))

HISTORY_FIELDS = [
    "timestamp",
    "aqi_time",
    "weather_time",
    "aqi",
    "pm25_aqi",
    "pm10_aqi",
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "precipitation",
]


def parse_time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp phai co mui gio.")
    return parsed


def write_city_data(row):
    table = dynamodb.Table(
        os.environ.get("DYNAMODB_TABLE", "aqi_city")
    )

    # DynamoDB dung Decimal thay cho float.
    data = json.loads(
        json.dumps(row, allow_nan=False),
        parse_float=Decimal,
    )

    observed = parse_time(data["timestamp"])
    data["timestamp"] = observed.astimezone(VN).isoformat(
        timespec="seconds"
    )

    now = datetime.now(VN)
    updated_at = now.isoformat(timespec="microseconds")

    current = {
        **data,
        "type": "CURRENT",
        "updated_at": updated_at,
    }

    try:
        table.put_item(
            Item=current,
            ConditionExpression=(
                "attribute_not_exists(#ts) OR #ts < :incoming"
            ),
            ExpressionAttributeNames={"#ts": "timestamp"},
            ExpressionAttributeValues={
                ":incoming": data["timestamp"],
            },
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != (
            "ConditionalCheckFailedException"
        ):
            raise
        # Ban ghi cu hoac trung: khong ghi de CURRENT.

    # Chi dua du lieu trong 24 gio gan nhat vao lich su.
    cutoff = now - timedelta(hours=24)
    if not cutoff < observed <= now:
        return

    key = {"city": data["city"], "type": "HISTORY_24H"}
    point = {
        field: data.get(field)
        for field in HISTORY_FIELDS
    }

    # Doc lai va thu lai neu Worker khac vua cap nhat lich su.
    for _ in range(5):
        old = table.get_item(
            Key=key,
            ConsistentRead=True,
        ).get("Item")

        existing = old.get("items", []) if old else []
        points = {}

        for item in existing:
            item_time = parse_time(item["timestamp"])
            if cutoff < item_time <= now:
                normalized = item_time.astimezone(VN).isoformat(
                    timespec="seconds"
                )
                points[normalized] = {
                    **item,
                    "timestamp": normalized,
                }

        # Cung timestamp chi giu mot diem.
        points[data["timestamp"]] = point

        replacement = {
            **(old or {}),
            **key,
            "items": [
                points[timestamp]
                for timestamp in sorted(points)
            ],
            "updated_at": updated_at,
            "write_version": uuid.uuid4().hex,
        }

        request = {"Item": replacement}

        if old is None:
            request.update(
                ConditionExpression="attribute_not_exists(#city)",
                ExpressionAttributeNames={"#city": "city"},
            )
        else:
            # So sanh danh sach cu de tranh mat cap nhat dong thoi,
            # ke ca khi ban ghi ban dau chua co write_version.
            names = {"#items": "items", "#version": "write_version"}
            values = {}

            if "items" in old:
                condition = "#items = :old_items"
                values[":old_items"] = existing
            else:
                condition = "attribute_not_exists(#items)"

            if "write_version" in old:
                condition += " AND #version = :old_version"
                values[":old_version"] = old["write_version"]
            else:
                condition += " AND attribute_not_exists(#version)"

            request.update(
                ConditionExpression=condition,
                ExpressionAttributeNames=names,
            )
            if values:
                request["ExpressionAttributeValues"] = values

        try:
            table.put_item(**request)
            return
        except ClientError as exc:
            if exc.response["Error"]["Code"] != (
                "ConditionalCheckFailedException"
            ):
                raise

    raise RuntimeError("Lich su bi cap nhat dong thoi; de SQS retry.")