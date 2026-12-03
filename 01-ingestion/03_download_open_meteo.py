import argparse
import json
import time
from pathlib import Path
import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIONS_FILE = PROJECT_ROOT / "data_bronze/openaq/metadata/stations_vn.json"
BASE_OUT_DIR = PROJECT_ROOT / "data_bronze/open_meteo/historical_weather"

# Chia theo từng năm để API phản hồi nhanh và tránh ReadTimeout
DATE_RANGES = [
    ("2024", "2023-12-31", "2024-12-31"),
    ("2025", "2025-01-01", "2025-12-31"),
    ("2026", "2026-01-01", "2026-11-25"),
]
TEST_LIMIT = None  # Đổi thành None khi muốn tải toàn bộ các trạm
MAX_RETRIES = 4

HOURLY_VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "wind_direction_10m",
    "precipitation",
    "surface_pressure",
]


def fetch_with_retry(session, url, params):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            # timeout=(connect_timeout, read_timeout)
            resp = session.get(url, params=params, timeout=(15, 120))
            if resp.status_code == 429:
                wait_sec = 60
                print(f"  -> Chạm rate limit (429), chờ {wait_sec}s rồi thử lại...")
                time.sleep(wait_sec)
                continue
            resp.raise_for_status()
            return resp.json()
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            wait_sec = attempt * 10
            print(f"  -> Lỗi mạng/Timeout (lần {attempt}/{MAX_RETRIES}): {e}")
            if attempt == MAX_RETRIES:
                raise
            print(f"  -> Chờ {wait_sec}s rồi thử lại...")
            time.sleep(wait_sec)
    raise RuntimeError("Hết số lần thử lại.")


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
        description="Tải dữ liệu Open-Meteo theo từng phần để chia cho nhiều người chạy song song."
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


def download_open_meteo_local(part=None, total_parts=4, dry_run=False):
    with open(STATIONS_FILE, "r", encoding="utf-8") as f:
        stations = json.load(f)

    if TEST_LIMIT:
        stations = stations[:TEST_LIMIT]

    total_stations = len(stations)
    stations = split_stations(stations, part, total_parts)
    part_label = f"phần {part}/{total_parts}" if part is not None else "toàn bộ"
    station_ids = [st["station_id"] for st in stations]
    print(f"[Open-Meteo] Đang chạy {part_label}: {len(stations)}/{total_stations} trạm | IDs: {station_ids}")

    if dry_run:
        for st in stations:
            print(f"  - {st['station_id']}: {st['station_name']}")
        return

    base_url = "https://archive-api.open-meteo.com/v1/archive"
    session = requests.Session()

    for idx, st in enumerate(stations, start=1):
        loc_id = st["station_id"]

        for year, start_date, end_date in DATE_RANGES:
            local_path = (
                BASE_OUT_DIR
                / f"station_id={loc_id}"
                / f"year={year}"
                / f"weather_{start_date}_{end_date}.json"
            )

            if local_path.exists():
                print(f"[{idx}/{len(stations)}] Bỏ qua trạm {loc_id} năm {year} (đã tải)")
                continue

            params = {
                "latitude": st["lat"],
                "longitude": st["lon"],
                "start_date": start_date,
                "end_date": end_date,
                "hourly": ",".join(HOURLY_VARS),
                "timezone": "UTC",
            }

            try:
                payload = fetch_with_retry(session, base_url, params)
            except Exception as e:
                print(f"[{idx}/{len(stations)}] THẤT BẠI trạm {loc_id} năm {year}: {e}")
                continue

            payload["station_id"] = loc_id
            payload["station_name"] = st["station_name"]

            local_path.parent.mkdir(parents=True, exist_ok=True)
            with open(local_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)

            print(f"[{idx}/{len(stations)}] Đã lưu: {local_path}")
            time.sleep(1.0)


if __name__ == "__main__":
    cli_args = parse_args()
    download_open_meteo_local(
        part=cli_args.part,
        total_parts=cli_args.total_parts,
        dry_run=cli_args.dry_run,
    )