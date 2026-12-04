import json
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIONS_FILE = PROJECT_ROOT / "data_bronze/openaq/metadata/stations_vn.json"
OPENAQ_DIR = PROJECT_ROOT / "data_bronze/openaq/measurements"
METEO_DIR = PROJECT_ROOT / "data_bronze/open_meteo/historical_weather"
AUDIT_OUT = PROJECT_ROOT / "bronze_audit_report.csv"


def audit_bronze():
    with open(STATIONS_FILE, "r", encoding="utf-8") as f:
        stations = json.load(f)

    valid_ids = {str(st["station_id"]) for st in stations}
    report_rows = []

    for st in stations:
        loc_id = st["station_id"]
        st_openaq_dir = OPENAQ_DIR / f"locationid={loc_id}"
        csv_files = sorted(st_openaq_dir.rglob("*.csv.gz")) if st_openaq_dir.exists() else []
        print(f"Đang quét trạm {loc_id} ({len(csv_files)} file)...", flush=True)

        total_rows = 0
        invalid_rows = 0
        null_rows = 0
        params_set = set()
        min_dt, max_dt = None, None

        for fp in csv_files:
            df = pd.read_csv(fp, compression="gzip", usecols=["datetime", "parameter", "value"])
            if df.empty:
                continue

            total_rows += len(df)
            null_rows += int(df["value"].isna().sum())
            invalid_rows += int((df["value"] < 0).sum())
            params_set.update(df["parameter"].dropna().unique().tolist())

            dt_series = pd.to_datetime(df["datetime"], utc=True, errors="coerce").dropna()
            if not dt_series.empty:
                f_min, f_max = dt_series.min(), dt_series.max()
                min_dt = f_min if min_dt is None or f_min < min_dt else min_dt
                max_dt = f_max if max_dt is None or f_max > max_dt else max_dt

        st_meteo_dir = METEO_DIR / f"station_id={loc_id}"
        meteo_files = list(st_meteo_dir.rglob("*.json")) if st_meteo_dir.exists() else []

        invalid_pct = round((invalid_rows / total_rows) * 100, 2) if total_rows else 0.0

        report_rows.append({
            "station_id": loc_id,
            "station_name": st["station_name"],
            "city_raw": st["city"],
            "openaq_files": len(csv_files),
            "meteo_files": len(meteo_files),
            "total_rows": total_rows,
            "invalid_neg_pct": invalid_pct,
            "null_rows": null_rows,
            "min_utc": min_dt.strftime("%Y-%m-%d") if min_dt else None,
            "max_utc": max_dt.strftime("%Y-%m-%d") if max_dt else None,
            "parameters": ",".join(sorted(params_set)),
        })

    # Kiểm tra thư mục thừa từ đợt chạy test cũ (nếu có)
    orphan_openaq = [
        p.name for p in OPENAQ_DIR.glob("locationid=*")
        if p.name.split("=")[-1] not in valid_ids
    ] if OPENAQ_DIR.exists() else []

    orphan_meteo = [
        p.name for p in METEO_DIR.glob("station_id=*")
        if p.name.split("=")[-1] not in valid_ids
    ] if METEO_DIR.exists() else []

    report_df = pd.DataFrame(report_rows)
    report_df.to_csv(AUDIT_OUT, index=False, encoding="utf-8-sig")

    print(f"Tổng số trạm hợp lệ: {len(stations)}")
    print(f"Đã xuất báo cáo chi tiết tại: {AUDIT_OUT}\n")
    print(
        report_df[
            ["station_id", "openaq_files", "meteo_files", "total_rows", "invalid_neg_pct", "min_utc", "max_utc", "parameters"]
        ].to_string(index=False)
    )

    if orphan_openaq or orphan_meteo:
        print("\n[CẢNH BÁO] Phát hiện thư mục thừa không nằm trong stations_vn.json:")
        if orphan_openaq:
            print(" - OpenAQ:", orphan_openaq)
        if orphan_meteo:
            print(" - Open-Meteo:", orphan_meteo)


if __name__ == "__main__":
    audit_bronze()