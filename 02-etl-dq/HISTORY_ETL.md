\# Historical OpenAQ and Weather ETL — Part 2



\## Scope



This run processes the historical data downloaded for Part 2:

9 stations mapped to Hanoi in stations\_vn.json.



These results cover Part 2 only, not the full group dataset.



\## Processing results



\- Input files: 2,258 compressed CSV files.

\- Input measurements: 162,802.

\- Clean measurements: 162,794.

\- Quarantined measurements: 8 negative NO2 values.

\- Conflicting measurements: 0.

\- Duplicate measurements removed: 0.

\- Observation range: 2024-01-29 to 2026-11-30.

\- The date range does not imply continuous hourly coverage.



Concentrations retain their original µg/m³ units.

Historical concentrations are stored separately from AQICN AQI indices.

AQI calculation has not been implemented for this historical dataset.



\## Weather join



\- Weather files: 27.

\- Weather input rows: 229,176.

\- Invalid weather rows: 0.

\- Joined measurements: 162,794.

\- Matched measurements: 162,442.

\- Unmatched measurements: 352.



OpenAQ and weather timestamps are normalized to UTC for an exact join

on station\_id and observation time. Output timestamps use UTC+7.



A LEFT JOIN preserves all clean OpenAQ measurements.

Unmatched records have weather\_matched=false and null weather fields.



Open-Meteo collection intentionally ends on 2026-11-25 UTC.

The 352 unmatched measurements belong to station 2161306,

from 2026-11-26T07:00:00+07:00 to 2026-11-30T00:00:00+07:00.



No additional Bronze files were downloaded.

For analyses requiring weather, filter weather\_matched=true.



\## S3 outputs



Bucket: urban-aqi-weather-lakehouse-369904858402

Region: ap-southeast-2



\- silver/openaq\_concentrations/part2/openaq\_clean.parquet

\- silver/openaq\_weather/part2/openaq\_weather\_joined.parquet

\- quarantine/openaq/part2/openaq\_quarantine.jsonl

\- reports/openaq/part2/quality\_summary.json

\- reports/openaq/part2/join\_quality\_summary.json



\## Local execution



Run from the repository root using the Python environment

containing pandas and pyarrow:



1\. python 02-etl-dq/src/inspect\_history.py

2\. python 02-etl-dq/src/process\_history.py

3\. python 02-etl-dq/src/join\_history\_weather.py



Scripts write results under 02-etl-dq/history\_local/.

Uploading these historical outputs to S3 is currently a separate step.

