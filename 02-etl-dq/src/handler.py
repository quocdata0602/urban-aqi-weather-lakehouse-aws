import hashlib
import json
import logging
import os

import awswrangler as wr
import boto3
import pandas as pd
from dynamodb_writer import write_city_data
from transform import transform_message
from validation import validate_message


logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")
sns = boto3.client("sns")


def save_json(bucket, key, value):
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(
            value, ensure_ascii=False, allow_nan=False
        ).encode("utf-8"),
        ContentType="application/json",
    )


def process_record(record):
    bucket = os.environ["LAKEHOUSE_BUCKET"]
    topic_arn = os.environ["ALERT_TOPIC_ARN"]
    body = record["body"]

    # Cung noi dung se dung cung duong dan khi SQS gui lai.
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()

    # Luu nguyen message truoc khi parse/kiem tra.
    # Dung prefix rieng de khong ghi de file cua Ingestion.
    raw_key = f"bronze/worker_messages/{digest}.json"
    s3.put_object(
        Bucket=bucket,
        Key=raw_key,
        Body=body.encode("utf-8"),
        ContentType="application/json",
    )

    try:
        message = json.loads(body)
    except ValueError:
        message = None
        errors = ["Message khong phai JSON hop le."]
    else:
        errors = validate_message(message)

    report_key = f"reports/data_quality/{digest}.json"

    if errors:
        save_json(bucket, report_key, {
            "status": "FAIL",
            "raw_key": raw_key,
            "errors": errors,
        })

        sns.publish(
            TopicArn=topic_arn,
            Subject="Urban AQI - Data Quality FAIL",
            Message=json.dumps({
                "raw_key": raw_key,
                "report_key": report_key,
                "errors": errors,
            }, ensure_ascii=False),
        )

        # Tra loi de SQS retry va chuyen DLQ theo cau hinh.
        raise ValueError("Message khong dat kiem tra chat luong.")

    row = transform_message(message)

    silver_key = (
        f"silver/aqi_weather/city={row['city']}/"
        f"date={row['date']}/{digest}.parquet"
    )

    # city va date nam trong duong dan partition.
    values = {
        key: value for key, value in row.items()
        if key not in ("city", "date")
    }

    numeric_fields = [
        "lat", "lon", "aqi",
        "pm25_aqi", "pm10_aqi", "o3_aqi",
        "no2_aqi", "so2_aqi", "co_aqi",
        "temperature_2m", "relative_humidity_2m",
        "wind_speed_10m", "wind_direction_10m",
        "precipitation", "surface_pressure",
    ]

    frame = pd.DataFrame([values])

    # Giu kieu double ke ca khi chat o nhiem bi null.
    for field in numeric_fields:
        frame[field] = pd.to_numeric(
            frame[field], errors="raise"
        ).astype("float64")

    wr.s3.to_parquet(
        df=frame,
        path=f"s3://{bucket}/{silver_key}",
        index=False,
        compression="snappy",
        dataset=False,
    )
    write_city_data(row)
    save_json(bucket, report_key, {
        "status": "PASS",
        "raw_key": raw_key,
        "silver_key": silver_key,
        "city": row["city"],
        "timestamp": row["timestamp"],
    })

    logger.info("Processed message: %s", digest)


def lambda_handler(event, context):
    failures = []

    for record in event["Records"]:
        try:
            process_record(record)
        except Exception:
            logger.exception(
                "Failed message: %s", record["messageId"]
            )
            failures.append({
                "itemIdentifier": record["messageId"]
            })

    return {"batchItemFailures": failures}