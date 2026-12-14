"""Extract all archived GFS samples used by the 30-day package replay.

The output consists of station-grid samples and a public message locator table.
The original manifests contain the field values extracted from NOAA archive byte ranges.
"""
import argparse
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

MANIFESTS = {
    "early": ("gfs_gust_manifest_multi.jsonl", "gfs_gust_manifest_multi00.jsonl"),
    "later": ("gfs_gust_manifest_newperiod.jsonl",),
}
FIELDS = ("issue_time", "valid_time", "lead_hours", "index_last_modified", "grib_url",
          "index_url", "byte_start", "byte_end", "message_sha256", "index_sha256")


def as_hour(value):
    return int(datetime.fromisoformat(value).timestamp() // 3600)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True, help="Directory containing the archived outputs/ folder")
    p.add_argument("--dates", type=Path, required=True, help="Rebuilt package_dates.csv")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    eligible = {period: defaultdict(set) for period in MANIFESTS}
    with args.dates.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            group = "later" if row["split"] == "LATER" else "early"
            start = int(row["epoch_start_hours"])
            for epoch in range(start, start + 720, 12):
                eligible[group][epoch - 12].add(int(row["station"]))
    receipt = {}
    with gzip.open(args.out / "archive_messages.csv.gz", "wt", encoding="utf-8", newline="") as locator:
        index = csv.writer(locator)
        index.writerow(("extract", *FIELDS))
        for group, names in MANIFESTS.items():
            with gzip.open(args.out / f"messages_{group}.csv.gz", "wt", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("station", "issue_h", "valid_h", "gust", "index_h"))
                for name in names:
                    digest = hashlib.sha256()
                    with (args.source / "outputs" / name).open("rb") as manifest:
                        for line in manifest:
                            digest.update(line)
                            msg = json.loads(line)
                            issue = as_hour(msg["issue_time"])
                            if issue not in eligible[group] or not 12 < msg["lead_hours"] <= 72:
                                continue
                            valid = as_hour(msg["valid_time"])
                            assert valid - issue == msg["lead_hours"]
                            index.writerow((group, *(msg[key] for key in FIELDS)))
                            last = parsedate_to_datetime(msg["index_last_modified"]).timestamp() / 3600
                            for station in msg["stations"]:
                                station_id = int(station["station_id"])
                                if station_id in eligible[group][issue]:
                                    writer.writerow((station_id, issue, valid, station["GUST_ms"], last))
                    receipt[name] = digest.hexdigest()
    for name in ("epochs_multi3.csv", "epochs_holdout.csv"):
        receipt[name] = hashlib.sha256((args.source / "outputs" / name).read_bytes()).hexdigest()
    (args.out / "input_sha256.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
