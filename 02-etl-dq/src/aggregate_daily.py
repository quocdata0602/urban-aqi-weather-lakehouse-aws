import argparse
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq


def aggregate_daily(input_dir):
    frames = []

    for path in sorted(Path(input_dir).rglob("*.parquet")):
        # Doc rieng tung file; lay partition tu duong dan.
        frame = pq.ParquetFile(path).read().to_pandas()
        partitions = dict(
            part.split("=", 1)
            for part in path.parent.parts
            if "=" in part
        )
        frame["city"] = partitions["city"]
        frame["partition_date"] = partitions["date"]
        frames.append(frame)

    if not frames:
        raise ValueError("Khong tim thay file Parquet.")

    data = pd.concat(frames, ignore_index=True)

    data["collected_at"] = pd.to_datetime(
        data["timestamp"], utc=True, errors="raise"
    )
    data["observed_at"] = pd.to_datetime(
        data["aqi_time"], utc=True, errors="raise"
    )

    local_observed = data["observed_at"].dt.tz_convert(
        "Asia/Ho_Chi_Minh"
    )
    data["date"] = local_observed.dt.strftime("%Y-%m-%d")

    # Mot quan trac AQI co the duoc thu thap nhieu lan.
    # Giu ban thu thap moi nhat cho cung thanh pho/tram/gio do.
    keys = ["city", "station_id", "observed_at"]
    data = data.sort_values("collected_at")

    # Khong tu chon neu hai ban cung thoi diem thu thap
    # nhung lai co AQI khac nhau.
    conflicts = data.groupby(
        keys + ["collected_at"]
    )["aqi"].nunique()
    if (conflicts > 1).any():
        raise ValueError("Co ban ghi cung khoa nhung AQI mau thuan.")

    observations = data.drop_duplicates(keys, keep="last")

    aqi_daily = observations.groupby(
        ["city", "date"], as_index=False
    ).agg(
        aqi_observation_count=("aqi", "count"),
        aqi_mean=("aqi", "mean"),
        aqi_max=("aqi", "max"),
        aqi_min=("aqi", "min"),
    )

    # Thoi tiet co timestamp rieng, tong hop theo ngay cua no.
    data["weather_observed_at"] = pd.to_datetime(
        data["weather_time"], utc=True, errors="raise"
    )
    data["weather_date"] = (
        data["weather_observed_at"]
        .dt.tz_convert("Asia/Ho_Chi_Minh")
        .dt.strftime("%Y-%m-%d")
    )

    weather = data.drop_duplicates(
        ["city", "weather_observed_at"], keep="last"
    )

    weather_daily = weather.groupby(
        ["city", "weather_date"], as_index=False
    ).agg(
        weather_observation_count=("temperature_2m", "count"),
        temperature_mean_c=("temperature_2m", "mean"),
        humidity_mean_percent=("relative_humidity_2m", "mean"),
    ).rename(columns={"weather_date": "date"})

    summary = aqi_daily.merge(
        weather_daily, on=["city", "date"], how="outer"
    ).sort_values(["city", "date"])

    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    summary = aggregate_daily(args.input)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary.to_parquet(output, index=False)

    print(summary.to_string(index=False))
    print(f"\nDa luu: {output}")
    print(f"So dong tong hop: {len(summary)}")


if __name__ == "__main__":
    main()