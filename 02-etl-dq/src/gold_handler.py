import logging
import os
import tempfile
from pathlib import Path

import boto3

from aggregate_daily import aggregate_daily


logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")

# File mau kiem thu, khong dua vao thong ke du lieu that.
EXCLUDED_FILES = {
    "d7b02177c9fdaa21bfd94d065cf05a2e940f2f7cec82b4a37c870682afc7f6d9.parquet"
}


def lambda_handler(event, context):
    bucket = os.environ["LAKEHOUSE_BUCKET"]
    prefix = "silver/aqi_weather/"
    output_key = "gold/city_daily_summary/city_daily_summary.parquet"

    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        input_dir = root / "silver"
        input_dir.mkdir()

        downloaded = 0
        paginator = s3.get_paginator("list_objects_v2")

        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                key = item["Key"]

                if not key.endswith(".parquet"):
                    continue

                relative = key[len(prefix):]
                parts = relative.split("/")

                # Chi nhan dung cau truc city=/date=/file.parquet.
                if (
                    len(parts) != 3
                    or not parts[0].startswith("city=")
                    or not parts[1].startswith("date=")
                ):
                    raise ValueError(f"Duong dan silver khong hop le: {key}")

                if parts[-1] in EXCLUDED_FILES:
                    continue

                if any(part in ("", ".", "..") for part in parts):
                    raise ValueError("Duong dan silver khong an toan.")

                local_path = input_dir.joinpath(*parts)
                local_path.parent.mkdir(parents=True, exist_ok=True)

                s3.download_file(bucket, key, str(local_path))
                downloaded += 1

        if downloaded == 0:
            raise ValueError("Khong co du lieu silver de tong hop.")

        summary = aggregate_daily(input_dir)
        output_path = root / "city_daily_summary.parquet"
        summary.to_parquet(output_path, index=False)

        # Chi ghi gold sau khi tong hop thanh cong.
        s3.upload_file(str(output_path), bucket, output_key)

        result = {
            "status": "PASS",
            "input_files": downloaded,
            "summary_rows": len(summary),
            "output_key": output_key,
        }
        logger.info("Gold summary: %s", result)
        return result