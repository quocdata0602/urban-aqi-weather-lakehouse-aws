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
MIN_ACTIVE_DATE = "2025-01-01"
OUTPUT_FILE = Path("data_bronze/openaq/metadata/stations_vn.json")


def fetch_vn_stations():
    if not OPENAQ_API_KEY:
        raise ValueError(
            "Thiếu biến môi trường OPENAQ_API_KEY. Hãy cấu hình trong file .env hoặc environment variables."
        )

    url = "https://api.openaq.org/v3/locations"
    headers = {"X-API-Key": OPENAQ_API_KEY}
    params = {"iso": "VN", "limit": 1000, "page": 1}

    stations = []
    while True:
        resp = requests.get(url, headers=headers, params=params, timeout=30)
        resp.raise_for_status()
        results = resp.json().get("results", [])
        if not results:
            break

        for loc in results:
            last_utc = (loc.get("datetimeLast") or {}).get("utc", "")
            coords = loc.get("coordinates") or {}
            if last_utc >= MIN_ACTIVE_DATE and coords.get("latitude") is not None:
                stations.append({
                    "station_id": loc["id"],
                    "station_name": loc.get("name"),
                    "city": loc.get("locality"),
                    "lat": coords["latitude"],
                    "lon": coords["longitude"],
                    "datetime_first": (loc.get("datetimeFirst") or {}).get("utc"),
                    "datetime_last": last_utc,
                })

        if len(results) < 1000:
            break
        params["page"] += 1

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(stations, f, ensure_ascii=False, indent=2)

    print(f"Đã lưu {len(stations)} trạm hợp lệ tại: {OUTPUT_FILE}")


if __name__ == "__main__":
    fetch_vn_stations()