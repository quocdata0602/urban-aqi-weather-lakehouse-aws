import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "02-etl-dq/history_all_local"
WEATHER = ROOT / "data_bronze/open_meteo/historical_weather"

UNITS = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "wind_speed_10m": "km/h",
    "wind_direction_10m": "°",
    "precipitation": "mm",
    "surface_pressure": "hPa",
}


def main():
    air = pd.read_parquet(OUTPUT / "openaq_clean.parquet")
    air["station_id"] = air["station_id"].astype(str)
    station_ids = set(air["station_id"])
    observed = pd.to_datetime(
        air["timestamp"], utc=True, errors="raise", format="mixed"
    )
    air["join_time"] = observed.dt.floor("h")
    air["weather_join_method"] = "station_and_containing_utc_hour"

    frames = []
    file_count = 0

    for path in sorted(WEATHER.rglob("weather_*.json")):
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        station_id = str(document.get("station_id"))

        if station_id not in station_ids:
            continue

        if (
            document.get("utc_offset_seconds") != 0
            or document.get("timezone") not in ("GMT", "UTC", "Etc/UTC")
        ):
            raise ValueError(f"Can kiem tra timezone: {path}")

        hourly = document["hourly"]
        units = document["hourly_units"]

        for field, expected in UNITS.items():
            if units.get(field) != expected:
                raise ValueError(f"Sai don vi {field}: {path}")

        fields = ["time", *UNITS]
        lengths = {len(hourly[field]) for field in fields}

        if len(lengths) != 1:
            raise ValueError(f"Cac mang khong cung do dai: {path}")

        frame = pd.DataFrame({
            field: hourly[field] for field in fields
        })
        frame["station_id"] = station_id
        frame["weather_source_file"] = str(path.relative_to(WEATHER))
        frames.append(frame)
        file_count += 1

    if not frames:
        raise ValueError("Khong tim thay thoi tiet cho cac tram OpenAQ.")

    weather = pd.concat(frames, ignore_index=True)
    weather["join_time"] = pd.to_datetime(
        weather["time"], utc=True, errors="coerce"
    )

    invalid = weather["join_time"].isna()

    for field in UNITS:
        weather[field] = pd.to_numeric(weather[field], errors="coerce")
        invalid |= ~np.isfinite(weather[field])

    invalid |= ~weather["relative_humidity_2m"].between(0, 100)
    invalid |= ~weather["wind_direction_10m"].between(0, 360)
    invalid |= weather["wind_speed_10m"].lt(0)
    invalid |= weather["precipitation"].lt(0)
    invalid |= weather["surface_pressure"].le(0)

    rejected = weather.loc[invalid].copy()
    valid = weather.loc[~invalid].copy()
    keys = ["station_id", "join_time"]
    conflicts = valid.groupby(keys)[list(UNITS)].nunique()
    if conflicts.gt(1).any(axis=1).any():
        raise ValueError(
            "Thoi tiet cung tram/gio nhung khac gia tri; can kiem tra."
        )

    before = len(valid)
    valid = valid.drop_duplicates(keys, keep="first")
    duplicates_removed = before - len(valid)

    valid["weather_time"] = (
        valid["join_time"]
        .dt.tz_convert("Asia/Ho_Chi_Minh")
        .map(lambda value: value.isoformat())
    )

    joined = air.merge(
        valid[
            keys + ["weather_time", "weather_source_file", *UNITS]
        ],
        on=keys,
        how="left",
        validate="many_to_one",
        indicator=True,
    )

    joined["weather_matched"] = joined["_merge"].eq("both")
    weather_observed = pd.to_datetime(
        joined["weather_time"],
        utc=True,
        errors="coerce",
        format="mixed",
    )
    air_observed = pd.to_datetime(
        joined["timestamp"],
        utc=True,
        errors="raise",
        format="mixed",
    )
    joined["weather_time_difference_minutes"] = (
        (air_observed - weather_observed).dt.total_seconds() / 60
    )

    matched = joined["weather_matched"]
    assert joined.loc[
        matched, "weather_time_difference_minutes"
    ].between(0, 60, inclusive="left").all()
    joined = joined.drop(columns=["_merge", "join_time"])

    assert len(joined) == len(air)

    joined.to_parquet(
        OUTPUT / "openaq_weather_joined.parquet", index=False
    )
    rejected.to_json(
        OUTPUT / "weather_quarantine.jsonl",
        orient="records", lines=True,
        force_ascii=False, date_format="iso",
    )

    summary = {
        "weather_files": file_count,
        "weather_input_rows": len(weather),
        "weather_invalid_rows": len(rejected),
        "weather_duplicates_removed": duplicates_removed,
        "air_input_rows": len(air),
        "joined_rows": len(joined),
        "matched_rows": int(joined["weather_matched"].sum()),
        "unmatched_rows": int((~joined["weather_matched"]).sum()),
    }

    (OUTPUT / "join_quality_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()