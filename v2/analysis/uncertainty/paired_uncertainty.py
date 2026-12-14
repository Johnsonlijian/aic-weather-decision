"""Deterministic paired inference on frozen TEST/LATER package runs.

Bootstrap units are occupied blocks of calendar start dates, not stations.
All sites and both paired policies in a selected temporal block stay together.
"""
from pathlib import Path
import argparse
import json
import hashlib
import numpy as np
import pandas as pd
from scipy.stats import t

HERE = Path(__file__).resolve().parent
KEYS = ["station", "epoch_start_hours"]
CONTRASTS = [
    ("calibrated", "no_weather"), ("calibrated_forced", "no_weather"),
    ("tuned_threshold", "calibrated"), ("tuned_threshold_forced", "calibrated_forced"),
    ("calibrated_static", "no_weather"), ("calibrated_rolling_free", "calibrated"),
    ("operating_limit", "no_weather"), ("matched_grid", "calibrated"),
]


def block_resample(values, assignments, draws, seed):
    labels, index = np.unique(assignments, return_inverse=True)
    sizes = np.bincount(index)
    groups = len(labels)
    totals = np.stack([np.bincount(index, weights=col) for col in values.T], axis=1)
    rng = np.random.default_rng(seed)
    multiplicities = rng.multinomial(groups, np.full(groups, 1 / groups), size=draws)
    means = (multiplicities @ totals) / (multiplicities @ sizes)[:, None]
    return groups, float(sizes.sum() ** 2 / (sizes @ sizes)), np.quantile(means, [0.025, 0.975], axis=0)


def main(runs_csv, draws, seed):
    runs = pd.read_csv(runs_csv)
    dates = pd.read_csv(HERE / "package_dates.csv")
    dates = dates.loc[dates.split.isin(["TEST", "LATER"])]
    sync = dates[dates.synchronized_disjoint]
    all_common = set.intersection(*[set(g.station) for _, g in sync.groupby(["split", "epoch_start_hours"])])
    assert len(all_common) > 1
    grid_rows, balanced_rows, cohort_rows = [], [], []
    for (period, scenario), group in runs.groupby(["split", "scenario"]):
        if period not in ("TEST", "LATER"):
            continue
        pivot = group.pivot(index=KEYS, columns="controller", values="cost").sort_index()
        available = dates[dates.split == period].set_index(KEYS).sort_index()
        if not pivot.index.equals(available.index) or pivot.isna().any().any():
            raise ValueError(f"Nonpaired or changed package support in {period}/{scenario}")
        meta = {"period": period, "scenario": scenario}
        start = pivot.index.get_level_values("epoch_start_hours").to_numpy()
        difference = np.stack([(pivot[policy] - pivot[ref]).to_numpy() for policy, ref in CONTRASTS], axis=1)
        for width in (7, 14, 30, 60):
            for shift in (0, width * 12):
                groups, effective, ci = block_resample(difference, (start - shift) // (width * 24), draws, seed)
                for c, (policy, ref) in enumerate(CONTRASTS):
                    grid_rows.append({**meta, "policy": policy, "reference": ref, "days": width,
                                      "origin_offset_hours": shift, "clusters": groups,
                                      "effective_cluster_count_by_size": effective, "n_packages": len(pivot),
                                      "mean": difference[:, c].mean(), "low": ci[0,c], "high": ci[1,c]})
        keep = available.synchronized_disjoint & available.index.get_level_values("station").isin(all_common)
        panel = pivot[keep]
        k = panel.index.get_level_values("epoch_start_hours").nunique()
        assert len(panel) == len(all_common) * k
        for policy, ref in CONTRASTS:
            diff = panel[policy] - panel[ref]
            cluster = diff.groupby("epoch_start_hours").mean()
            assert (np.diff(cluster.index) >= 720).all()
            estimate, se = cluster.mean(), cluster.std(ddof=1) / np.sqrt(k)
            half = t.ppf(0.975, df=k-1) * se
            omitted = (cluster.sum() - cluster) / (k - 1)
            balanced_rows.append({**meta, "policy": policy, "reference": ref, "stations": len(all_common),
                                  "disjoint_30day_cohorts": k, "n_packages": len(panel), "mean": estimate,
                                  "cohort_t_low": estimate - half, "cohort_t_high": estimate + half,
                                  "loo_min": omitted.min(), "loo_max": omitted.max(),
                                  "negative_cohorts": int((cluster < 0).sum()), "positive_cohorts": int((cluster > 0).sum())})
            for start_h, effect in cluster.items():
                cohort_rows.append({**meta, "policy": policy, "reference": ref,
                                    "epoch_start_hours": start_h, "mean": effect})
    pd.DataFrame(grid_rows).to_csv(HERE / "cluster_sensitivity.csv", index=False, float_format="%.8f")
    balanced = pd.DataFrame(balanced_rows)
    balanced.to_csv(HERE / "balanced_disjoint_sensitivity.csv", index=False, float_format="%.8f")
    pd.DataFrame(cohort_rows).to_csv(HERE / "balanced_cohorts.csv", index=False, float_format="%.8f")
    (HERE / "uncertainty_settings.json").write_text(json.dumps({
        "draws": draws, "seed": seed, "run_sha256": hashlib.sha256(Path(runs_csv).read_bytes()).hexdigest(),
        "common_stations": sorted(all_common), "calibration_retuned_in_resampling": False,
        "units": "L per constructed work package",
    }, indent=2) + "\n", encoding="utf-8")
    print(balanced.loc[(balanced.reference == "no_weather") & balanced.policy.isin(["calibrated","calibrated_forced"]),
                       ["period","scenario","policy","mean","cohort_t_low","cohort_t_high","loo_min","loo_max"]].round(3).to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=HERE.parent / "package" / "selected_runs.csv")
    parser.add_argument("--draws", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=20535)
    args = parser.parse_args()
    main(args.runs, args.draws, args.seed)
