import json
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "02-etl-dq/history_all_local"
SOURCE = OUTPUT / "openaq_clean.parquet"

# EPA AQI breakpoints, applied consistently to all historical dates.
# concentration_low, concentration_high, index_low, index_high
BREAKPOINTS = {
    "pm25": [
        ("0.0", "9.0", 0, 50),
        ("9.1", "35.4", 51, 100),
        ("35.5", "55.4", 101, 150),
        ("55.5", "125.4", 151, 200),
        ("125.5", "225.4", 201, 300),
        ("225.5", "325.4", 301, 500),
    ],
    "pm10": [
        ("0", "54", 0, 50),
        ("55", "154", 51, 100),
        ("155", "254", 101, 150),
        ("255", "354", 151, 200),
        ("355", "424", 201, 300),
        ("425", "604", 301, 500),
    ],
}


def calculate_index(parameter, concentration):
    bands = BREAKPOINTS[parameter]

    for low, high, index_low, index_high in bands:
        low, high = Decimal(low), Decimal(high)
        if low <= concentration <= high:
            break
    else:
        # Above the final breakpoint: extrapolate, do not cap at 500.
        if concentration < 0:
            raise ValueError("Negative concentration.")
        low, high, index_low, index_high = bands[-1]
        low, high = Decimal(low), Decimal(high)

    index = (
        Decimal(index_high - index_low)
        / (high - low)
        * (concentration - low)
        + Decimal(index_low)
    )
    return int(index.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def main():
    data = pd.read_parquet(SOURCE)
    data = data.loc[
        data["parameter"].isin(BREAKPOINTS)
    ].copy()

    if data.empty:
        raise ValueError("No PM2.5 or PM10 observations.")

    if not data["units"].eq("µg/m³").all():
        raise ValueError("Unexpected concentration units.")

    data["observed"] = pd.to_datetime(
        data["timestamp"], utc=True, errors="raise"
    )
    local_time = data["observed"].dt.tz_convert(
        "Asia/Ho_Chi_Minh"
    )
    data["day"] = local_time.dt.strftime("%Y-%m-%d")
    data["hour"] = data["observed"].dt.floor("h")

    keys = ["city", "station_id", "sensor_id", "parameter"]
    input_pm_rows = len(data)

    values = pd.to_numeric(data["concentration"], errors="raise")
    if (
        values.isna().any()
        or values.isin([float("inf"), float("-inf")]).any()
        or values.lt(0).any()
    ):
        raise ValueError("Invalid concentration in clean input.")

    data["concentration"] = values

    data = (
        data.groupby(keys + ["day", "hour"], as_index=False)
        .agg(
            concentration=("concentration", "mean"),
            hourly_sample_count=("concentration", "size"),
        )
    )

    rows = []

    for key, group in data.groupby(keys + ["day"], sort=True):
        city, station, sensor, parameter, day = key
        values = [
            Decimal(str(value))
            for value in group["concentration"]
        ]

        if any(not value.is_finite() or value < 0 for value in values):
            raise ValueError("Invalid concentration in clean input.")

        count = group["hour"].nunique()
        mean = sum(values, Decimal("0")) / Decimal(len(values))

        result = {
            "city": str(city),
            "station_id": str(station),
            "sensor_id": str(sensor),
            "date": day,
            "parameter": parameter,
            "units": "µg/m³",
            "valid_hours": int(count),
            "required_hours": 24,
            "source_sample_count": int(
                group["hourly_sample_count"].sum()
            ),
            "min_samples_per_observed_hour": int(
                group["hourly_sample_count"].min()
            ),
            "coverage_policy": "24_observed_hour_bins",
            "mean_available_hours": float(mean),
            "concentration_24h_truncated": None,
            "aqi_subindex": None,
            "status": "INSUFFICIENT_HOURS",
            "timezone": "Asia/Ho_Chi_Minh",
            "method": "EPA_PM_breakpoints_2026_hourly_mean_24bins",
            "source": "openaq",
        }

        if count == 24:
            precision = Decimal("0.1") if parameter == "pm25" else Decimal("1")
            truncated = mean.quantize(precision, rounding=ROUND_DOWN)
            result.update({
                "concentration_24h_truncated": float(truncated),
                "aqi_subindex": calculate_index(parameter, truncated),
                "status": "PASS",
            })

        rows.append(result)

    daily = pd.DataFrame(rows)
    daily["aqi_subindex"] = pd.array(
        daily["aqi_subindex"], dtype="Int64"
    )

    OUTPUT.mkdir(parents=True, exist_ok=True)
    destination = OUTPUT / "openaq_pm_daily_aqi.parquet"
    daily.to_parquet(destination, index=False)

    counts = (
        daily.groupby(["parameter", "status"])
        .size()
        .reset_index(name="rows")
    )
    summary = {
        "input_pm_rows": input_pm_rows,
        "hourly_pm_rows": len(data),
        "daily_sensor_pollutant_rows": len(daily),
        "counts": counts.to_dict(orient="records"),
        "method": "EPA_PM_breakpoints_2026_hourly_mean_24bins",
        "scope": "PM2.5 and PM10 subindices; not overall AQI",
    }
    (OUTPUT / "pm_aqi_quality_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("\nSaved:", destination)


if __name__ == "__main__":
    main()