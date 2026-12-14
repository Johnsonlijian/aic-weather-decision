"""Reconstruct station packages and check decision-time forecasts against message manifests.

Read-only inputs in the original project. All outputs are written next to this file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DEFAULT_SOURCE = HERE.parents[2] / "AiC_Weather_Decision_Project_v1"
HOUR = 3_600_000_000_000


def hours(s):
    return pd.to_datetime(s, utc=True).dt.as_unit("ns").astype("int64") // HOUR


def utc(hour):
    return pd.Timestamp(int(hour), unit="h", tz="UTC").isoformat()


def select_nonoverlap(counts):
    """Maximum-coverage subset of globally disjoint 30-day dates; tie = earliest sequence."""
    dates = np.asarray(counts.index)
    best = [(0, ())]
    for i, date in enumerate(dates):
        previous = np.searchsorted(dates[:i], date - 720, side="right")
        weight, chosen = best[previous]
        include = (weight + int(counts.loc[date]), chosen + (int(date),))
        exclude = best[-1]
        best.append(min((include, exclude), key=lambda candidate: (-candidate[0], candidate[1])))
    return set(best[-1][1])


def collect_manifests(files, issue_set):
    rows = []
    for file in files:
        with file.open(encoding="utf-8") as stream:
            for line in stream:
                record = json.loads(line)
                issue = int(datetime.fromisoformat(record["issue_time"]).timestamp() / 3600)
                if issue not in issue_set:
                    continue
                valid = int(datetime.fromisoformat(record["valid_time"]).timestamp() / 3600)
                assert valid - issue == int(record["lead_hours"])
                modified = record.get("index_last_modified")
                modified_hour = parsedate_to_datetime(modified).timestamp() / 3600 if modified else np.nan
                for station in record["stations"]:
                    rows.append((int(station["station_id"]), issue, valid,
                                 float(station["GUST_ms"]), modified_hour))
    return pd.DataFrame(rows, columns=["station", "issue_h", "valid_h", "gust", "index_h"])


def main(source: Path, epochs_only: bool = False, message_extracts: Path | None = None):
    output = source / "outputs"
    selections, records, audit, incomplete = [], [], [], []
    for name, files, splits in [
        ("epochs_multi3.csv", ["gfs_gust_manifest_multi.jsonl", "gfs_gust_manifest_multi00.jsonl"], ["CAL", "TEST"]),
        ("epochs_holdout.csv", ["gfs_gust_manifest_newperiod.jsonl"], ["LATER"]),
    ]:
        columns = ["station_id", "epoch", "run_issue", "decision_margin_hours", "block_max_L12",
                   "obs_max_gust_L12", "L12_thr12.0", "split"]
        epochs = pd.read_csv(output / name, usecols=columns).rename(columns={"station_id": "station"})
        if splits == ["LATER"]:
            epochs["split"] = "LATER"
        epochs["epoch_h"] = hours(epochs.epoch)
        epochs["issue_h"] = hours(epochs.run_issue)
        epochs = epochs[epochs.split.isin(splits) & (epochs.epoch_h % 12 == 0)].copy()
        assert not epochs.duplicated(["station", "epoch_h"]).any()
        assert (epochs.epoch_h - epochs.issue_h == epochs.decision_margin_hours).all()
        assert ((epochs.obs_max_gust_L12 > 12) == epochs["L12_thr12.0"]).all()
        epochs["start"] = pd.Series(dtype=float)
        for (split, station), data in epochs.groupby(["split", "station"]):
            ordered = data.sort_values("epoch_h")
            for _, section in ordered.groupby(ordered.epoch_h.diff().ne(12).cumsum()):
                for off in range(0, len(section) - 59, 60):
                    package = section.iloc[off:off + 60]
                    start = int(package.epoch_h.iloc[0])
                    epochs.loc[package.index, "start"] = start
                    selections.append({"split": split, "station": station, "epoch_start_hours": start,
                                       "start_utc": utc(start), "end_utc_exclusive": utc(start + 720)})
        if epochs_only:
            continue
        active = epochs.dropna(subset=["start"])[["station", "epoch_h", "issue_h", "split", "start", "block_max_L12"]].copy()
        if message_extracts is None:
            messages = collect_manifests([output / f for f in files], set(active.issue_h))
        else:
            extract = "messages_later.csv.gz" if splits == ["LATER"] else "messages_early.csv.gz"
            messages = pd.read_csv(message_extracts / extract, float_precision="round_trip")
        # Check only valid instants strictly after this decision and within the active 12 h.
        joined = active.merge(messages, on=["station", "issue_h"])
        window = joined.loc[(joined.valid_h > joined.epoch_h) & (joined.valid_h <= joined.epoch_h + 12)]
        grouped = window.groupby(["station", "epoch_h"]).agg(fx=("gust", "max"), count=("valid_h", "nunique"),
                                                             last_index=("index_h", "max")).reset_index()
        verified = active.merge(grouped, on=["station", "epoch_h"], how="left", validate="one_to_one")
        incomplete.append(verified.loc[verified["count"].ne(2), [
            "split", "station", "start", "epoch_h", "issue_h", "count"]])
        for split, sel in verified.groupby("split"):
            error = (sel.fx - sel.block_max_L12).abs()
            audit.append({
                "split": split, "station_decisions": len(sel),
                "missing_manifest_forecast": int(sel.fx.isna().sum()),
                "mismatching_block_max": int((error > 1e-5).sum()),
                "maximum_absolute_error_ms": float(error.max()),
                "two_six_hourly_valid_instants": int(sel["count"].eq(2).sum()),
                "min_run_age_hours": int((sel.epoch_h - sel.issue_h).min()),
                "max_run_age_hours": int((sel.epoch_h - sel.issue_h).max()),
                "nominal_latency_violations": int((sel.issue_h + 4 > sel.epoch_h).sum()),
                "index_timestamp_missing": int(sel.last_index.isna().sum()),
                "index_modified_later_than_epoch": int((sel.last_index > sel.epoch_h).sum()),
                "distinct_archive_runs": int(sel.issue_h.nunique()),
            })
    selection = pd.DataFrame(selections)
    selection["synchronized_disjoint"] = False
    for split, sub in selection.groupby("split"):
        counts = sub.groupby("epoch_start_hours").size()
        retained_dates = select_nonoverlap(counts)
        retained = sub.epoch_start_hours.isin(retained_dates)
        selection.loc[sub.index, "synchronized_disjoint"] = retained
        start = sub.epoch_start_hours.to_numpy()
        dates = np.sort(start)
        pairs = sum(np.searchsorted(dates, dates + 720, side="left") - np.arange(len(dates)) - 1)
        for days in (7, 14, 30, 60):
            group = start // (24 * days)
            cross = ((abs(start[:, None] - start[None, :]) < 720) & (group[:, None] != group[None, :]))
            records.append({"split": split, "packages": len(sub), "stations": sub.station.nunique(),
                            "unique_starts": len(counts), "first_start": utc(start.min()),
                            "last_end": utc(start.max()+720), "block_days": days,
                            "calendar_clusters": len(np.unique(group)), "overlapping_pairs": int(pairs),
                            "cross_cluster_overlapping_pairs": int(np.triu(cross, 1).sum()),
                            "disjoint_cohort_packages": int(retained.sum()), "disjoint_cohorts": len(retained_dates)})
    selection.to_csv(HERE / "package_dates.csv", index=False)
    pd.DataFrame(records).to_csv(HERE / "calendar_support.csv", index=False)
    if epochs_only:
        return
    pd.DataFrame(audit).to_csv(HERE / "source_audit.csv", index=False)
    pd.concat(incomplete, ignore_index=True).rename(columns={"start": "epoch_start_hours"}).to_csv(
        HERE / "partial_forecast_windows.csv", index=False)
    if message_extracts is not None:
        return
    files = ["epochs_multi3.csv", "epochs_holdout.csv", "gfs_gust_manifest_multi.jsonl",
             "gfs_gust_manifest_multi00.jsonl", "gfs_gust_manifest_newperiod.jsonl"]
    hashes = {name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in files}
    (HERE / "input_sha256.json").write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8")
    print(pd.DataFrame(audit).to_string(index=False))
    print(pd.DataFrame(records).to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--epochs-only", action="store_true",
                        help="Rebuild package dates and calendar support from the two processed epoch tables.")
    parser.add_argument("--message-extracts", type=Path,
                        help="Read the distributed station-by-valid-time extracts in this directory.")
    args = parser.parse_args()
    main(args.source, args.epochs_only, args.message_extracts)
