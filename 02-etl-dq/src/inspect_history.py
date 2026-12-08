import csv
import gzip
from collections import Counter
from pathlib import Path

root = Path("data_bronze/openaq/measurements")
counts = Counter()
stations = set()
files = 0
rows = 0

for path in root.rglob("*.csv.gz"):
    with gzip.open(
        path, "rt", encoding="utf-8-sig", newline=""
    ) as file:
        for row in csv.DictReader(file):
            stations.add(row["location_id"])
            counts[(row["parameter"], row["units"])] += 1
            rows += 1

    files += 1

print(f"So file: {files}")
print(f"So dong: {rows}")
print(f"So tram co du lieu: {len(stations)}")

print("\nLoai chat | Don vi | So dong")
for (parameter, units), count in sorted(counts.items()):
    print(f"{parameter} | {units} | {count}")

print("\nMa tram:")
print(", ".join(sorted(stations)))