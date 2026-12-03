import argparse
import json
from pathlib import Path
import boto3
from botocore import UNSIGNED
from botocore.config import Config

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIONS_FILE = PROJECT_ROOT / "data_bronze/openaq/metadata/stations_vn.json"
BASE_OUT_DIR = PROJECT_ROOT / "data_bronze/openaq/measurements"
SOURCE_BUCKET = "openaq-data-archive"

START_YEAR, START_MONTH = 2024, 1
END_YEAR, END_MONTH = 2026, 11
TEST_LIMIT = None  # Đổi thành None khi muốn tải toàn bộ các trạm


def generate_year_months(sy, sm, ey, em):
    y, m = sy, sm
    while (y, m) <= (ey, em):
        yield y, m
        m += 1
        if m > 12:
            m = 1
            y += 1


def split_stations(stations, part, total_parts):
    """Chia danh sách trạm thành các phần đều nhau theo chỉ số 1-based."""
    if part is None:
        return stations
    n = len(stations)
    base, rem = divmod(n, total_parts)
    start = (part - 1) * base + min(part - 1, rem)
    end = start + base + (1 if part <= rem else 0)
    return stations[start:end]


def parse_args():
    parser = argparse.ArgumentParser(
        description="Tải dữ liệu OpenAQ theo từng phần để chia cho nhiều người chạy song song."
    )
    parser.add_argument(
        "--part",
        type=int,
        default=None,
        help="Số thứ tự phần cần chạy (1..total-parts). Bỏ trống để chạy toàn bộ.",
    )
    parser.add_argument(
        "--total-parts",
        type=int,
        default=4,
        help="Tổng số phần chia (mặc định: 4).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ in danh sách trạm được giao rồi thoát, không tải dữ liệu.",
    )
    args = parser.parse_args()
    if args.total_parts < 1:
        parser.error("--total-parts phải >= 1")
    if args.part is not None and not (1 <= args.part <= args.total_parts):
        parser.error(f"--part phải nằm trong khoảng 1..{args.total_parts}")
    return args


def download_openaq_local(part=None, total_parts=4, dry_run=False):
    with open(STATIONS_FILE, "r", encoding="utf-8") as f:
        stations = json.load(f)

    if TEST_LIMIT:
        stations = stations[:TEST_LIMIT]

    total_stations = len(stations)
    stations = split_stations(stations, part, total_parts)
    part_label = f"phần {part}/{total_parts}" if part is not None else "toàn bộ"
    station_ids = [st["station_id"] for st in stations]
    print(f"[OpenAQ] Đang chạy {part_label}: {len(stations)}/{total_stations} trạm | IDs: {station_ids}")

    if dry_run:
        for st in stations:
            print(f"  - {st['station_id']}: {st['station_name']}")
        return

    # Kết nối ẩn danh vào kho public của OpenAQ, không cần tài khoản AWS
    s3_public = boto3.client(
        "s3",
        region_name="us-east-1",
        config=Config(signature_version=UNSIGNED),
    )

    months = list(generate_year_months(START_YEAR, START_MONTH, END_YEAR, END_MONTH))
    downloaded = 0
    skipped = 0

    for st in stations:
        loc_id = st["station_id"]
        station_files = 0

        for year, month in months:
            prefix = f"records/csv.gz/locationid={loc_id}/year={year}/month={month:02d}/"
            paginator = s3_public.get_paginator("list_objects_v2")

            for page in paginator.paginate(Bucket=SOURCE_BUCKET, Prefix=prefix):
                for obj in page.get("Contents", []):
                    src_key = obj["Key"]
                    filename = src_key.split("/")[-1]
                    local_path = BASE_OUT_DIR / f"locationid={loc_id}" / f"year={year}" / f"month={month:02d}" / filename

                    if local_path.exists():
                        skipped += 1
                        continue

                    local_path.parent.mkdir(parents=True, exist_ok=True)
                    s3_public.download_file(SOURCE_BUCKET, src_key, str(local_path))
                    downloaded += 1
                    station_files += 1

        print(f"Trạm {loc_id} ({st['station_name']}): tải mới {station_files} file")

    print(f"Hoàn tất! Tải mới: {downloaded} file | Bỏ qua (đã có): {skipped} file.")


if __name__ == "__main__":
    cli_args = parse_args()
    download_openaq_local(
        part=cli_args.part,
        total_parts=cli_args.total_parts,
        dry_run=cli_args.dry_run,
    )