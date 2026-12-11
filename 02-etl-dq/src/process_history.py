import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data_bronze/openaq/measurements"
METADATA = ROOT / "data_bronze/openaq/metadata/stations_vn.json"
OUTPUT = ROOT / "02-etl-dq/history_all_local"

CITY_NAMES = {
    "Hanoi": "hanoi",
    "Ho Chi Minh City": "hochiminh",
    "Da Nang": "danang",
    "Haiphong": "haiphong",
    "Can Tho": "cantho",
}
POLLUTANTS = {"pm25", "pm10", "o3", "no2", "so2", "co"}
CITY_OVERRIDES = {
    "7441": "hanoi",
    "3276359": "hochiminh",
    "6068138": "hochiminh",
    "6123215": "hanoi",
}
REQUIRED = [
    "location_id", "sensors_id", "location",
    "datetime", "lat", "lon", "parameter", "units", "value",
]


def main():
    stations = json.loads(METADATA.read_text(encoding="utf-8-sig"))
    station_map = {}

    for station in stations:
        key = str(station["station_id"])
        if key in station_map:
            raise ValueError(f"Metadata trung station_id: {key}")
        station_map[key] = station

    frames = []
    files = sorted(SOURCE.rglob("*.csv.gz"))

    for path in files:
        frame = pd.read_csv(
            path, dtype=str, encoding="utf-8-sig",
            keep_default_na=False,
        )

        missing = set(REQUIRED) - set(frame.columns)
        if missing:
            raise ValueError(f"{path}: thieu cot {sorted(missing)}")

        frame = frame[REQUIRED].copy()
        frame["source_file"] = str(path.relative_to(SOURCE))
        frame["source_row"] = range(2, len(frame) + 2)
        frames.append(frame)

    if not frames:
        raise ValueError("Khong co file lich su.")

    data = pd.concat(frames, ignore_index=True)
    input_rows = len(data)
    in_scope = data["parameter"].str.strip().isin(POLLUTANTS)
    excluded = data.loc[~in_scope].copy()
    data = data.loc[in_scope].copy()
    reasons = pd.Series("", index=data.index, dtype="string")

    def reject(mask, reason):
        reasons.loc[mask] = reasons.loc[mask] + reason + "; "

    for column in REQUIRED:
        data[column] = data[column].str.strip()
        reject(data[column].eq(""), f"missing_{column}")

    data["city"] = data["location_id"].map(
        lambda key: CITY_OVERRIDES.get(key)
        or CITY_NAMES.get(station_map.get(key, {}).get("city"))
    )
    data["city_mapping_source"] = data["location_id"].map(
        lambda key: (
            "etl_override_from_metadata_name_coordinates"
            if key in CITY_OVERRIDES
            else "bronze_metadata_city"
        )
    )
    reject(data["city"].isna(), "unknown_city_or_station")
    reject(~data["parameter"].isin(POLLUTANTS), "invalid_parameter")

    reject(data["units"].ne("µg/m³"), "unexpected_unit")

    for column in ("value", "lat", "lon"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
        reject(
            data[column].isna()
            | data[column].isin([float("inf"), float("-inf")]),
            f"invalid_{column}",
        )

    reject(data["value"].lt(0), "negative_concentration")
    reject(~data["lat"].between(-90, 90), "invalid_latitude")
    reject(~data["lon"].between(-180, 180), "invalid_longitude")

    # Khong am tham coi timestamp thieu timezone la UTC.
    has_offset = data["datetime"].str.contains(
        r"(?:Z|[+-]\d{2}:\d{2})$", regex=True, na=False
    )
    reject(~has_offset, "missing_timezone")

    data["observed_at"] = pd.to_datetime(
        data["datetime"], utc=True, errors="coerce", format="mixed"
    )
    reject(data["observed_at"].isna(), "invalid_datetime")

    invalid = data.loc[reasons.ne("")].copy()
    invalid["errors"] = reasons.loc[invalid.index]

    valid = data.loc[reasons.eq("")].copy()

    keys = ["location_id", "sensors_id", "parameter", "observed_at"]

    # Cach ly toan bo nhom cung khoa nhung khac nong do.
    value_counts = valid.groupby(keys)["value"].transform("nunique")
    conflicts = valid.loc[value_counts.gt(1)].copy()
    conflicts["errors"] = "conflicting_concentrations"

    candidates = valid.loc[~value_counts.gt(1)].copy()
    clean = candidates.drop_duplicates(keys, keep="first").copy()
    duplicate_rows = len(candidates) - len(clean)

    clean["timestamp"] = (
        clean["observed_at"]
        .dt.tz_convert("Asia/Ho_Chi_Minh")
        .map(lambda value: value.isoformat())
    )
    clean["date"] = clean["timestamp"].str[:10]
    clean["source"] = "openaq"
    clean = clean.rename(columns={
        "location_id": "station_id",
        "sensors_id": "sensor_id",
        "location": "station_name",
        "value": "concentration",
    })

    columns = [
        "city", "city_mapping_source",
        "station_id", "sensor_id", "station_name",
        "timestamp", "date", "lat", "lon",
        "parameter", "units", "concentration",
        "source", "source_file", "source_row",
    ]
    clean = clean[columns].sort_values(
        ["city", "station_id", "timestamp", "parameter", "sensor_id"]
    )

    OUTPUT.mkdir(parents=True, exist_ok=True)
    excluded.to_parquet(
        OUTPUT / "openaq_out_of_scope.parquet",
        index=False,
    )
    clean.to_parquet(OUTPUT / "openaq_clean.parquet", index=False)

    quarantine = pd.concat([invalid, conflicts], ignore_index=True)
    quarantine.to_json(
        OUTPUT / "openaq_quarantine.jsonl",
        orient="records", lines=True,
        force_ascii=False, date_format="iso",
    )

    summary = {
        "input_files": len(files),
        "input_rows": input_rows,
        "in_scope_rows": len(data),
        "out_of_scope_rows": len(excluded),
        "out_of_scope_parameters": {
            str(key): int(value)
            for key, value in excluded["parameter"].value_counts().items()
        },
        "stations_in_clean": int(clean["station_id"].nunique()),
        "clean_rows_by_city": {
            str(key): int(value)
            for key, value in clean["city"].value_counts().items()
        },
        "invalid_rows": len(invalid),
        "conflicting_rows": len(conflicts),
        "duplicate_rows_removed": duplicate_rows,
        "clean_rows": len(clean),
        "cities": sorted(clean["city"].unique().tolist()),
        "first_observed": (
            clean["timestamp"].min() if len(clean) else None
        ),
        "last_observed": (
            clean["timestamp"].max() if len(clean) else None
        ),
    }

    assert input_rows == (
        len(excluded)
        + len(invalid)
        + len(conflicts)
        + duplicate_rows
        + len(clean)
    )

    (OUTPUT / "quality_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()