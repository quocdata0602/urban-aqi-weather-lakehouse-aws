import json
import os
from pathlib import Path
import requests
from datetime import datetime

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    load_dotenv()
except ImportError:
    pass

OPENAQ_API_KEY = os.getenv("OPENAQ_API_KEY")
MIN_ACTIVE_DATE = "2024-01-01"
MIN_ACTIVE_DAYS = 30
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_FILE = PROJECT_ROOT / "data_bronze/openaq/metadata/stations_vn.json"


def parse_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def fetch_vn_stations():
    url = "https://api.openaq.org/v3/locations"
    headers = {"X-API-Key": OPENAQ_API_KEY}
    params = {"iso": "VN", "limit": 1000, "page": 1}

    stations = []
    skipped_short = 0
    while True:
        resp = requests.get(url, headers=headers, params=params, timeout=30)
        resp.raise_for_status()
        results = resp.json().get("results", [])
        if not results:
            break

        for loc in results:
            first_utc = (loc.get("datetimeFirst") or {}).get("utc")
            last_utc = (loc.get("datetimeLast") or {}).get("utc", "")
            coords = loc.get("coordinates") or {}

            if (
                last_utc < MIN_ACTIVE_DATE
                or coords.get("latitude") is None
                or coords.get("longitude") is None
            ):
                continue

            d_first = parse_utc(first_utc)
            d_last = parse_utc(last_utc)
            if not d_first or not d_last or (d_last - d_first).days < MIN_ACTIVE_DAYS:
                skipped_short += 1
                continue

            stations.append({
                "station_id": loc["id"],
                "station_name": loc.get("name"),
                "city": loc.get("locality"),
                "lat": coords["latitude"],
                "lon": coords["longitude"],
                "datetime_first": first_utc,
                "datetime_last": last_utc,
                "active_days": (d_last - d_first).days,
            })

        if len(results) < 1000:
            break
        params["page"] += 1

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(stations, f, ensure_ascii=False, indent=2)

    print(
        f"Đã lưu {len(stations)} trạm hợp lệ (>= {MIN_ACTIVE_DAYS} ngày) tại: {OUTPUT_FILE} "
        f"| Đã loại {skipped_short} trạm ngắn ngày."
    )


if __name__ == "__main__":
    fetch_vn_stations()