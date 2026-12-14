"""Decision-time replay of wind-sensitive packages; run with the two archived epoch CSVs.

python replay.py --original /path/to/AiC_Weather_Decision_Project_v1 --out /path/to/results
The simulator writes only to --out. All monetary quantities are multiples of base L.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from submitted_calibration import BinnedCalibrator


HORIZON = 60
TASK = ("mobilise", "ground_prep", "crane_erect", "lift_A", "lift_B", "joint_A",
        "joint_B", "lift_C", "inspection", "dismantle")
DURATION = np.array([2, 2, 3, 2, 2, 2, 2, 2, 1, 2])
PRED = ((), (0,), (1,), (2,), (2,), (3,), (4,), (5, 6), (7,), (8,))
SENSITIVE = np.array([False, False, True, True, True, True, True, True, False, True])
PROB = [0.02, 0.05, 0.1, 0.2, 0.35, 0.5, 0.7]
GUST = [7, 9, 11, 12, 13, 15, 18, 21]


@dataclass(frozen=True)
class Tariff:
    cranes: int = 1
    idle: float = 0.02
    cancel: float = 0.5
    late: float = 0.3
    exposure: float = 1.
    rework: float = 0.25


BASE = Tariff()
TARIFF = {
    "base": BASE,
    "slack_resources": replace(BASE, cranes=2, idle=0.01, late=0.1),
    "high_adjustment_cost": replace(BASE, cancel=8., rework=0.75),
    "weak_weather_impact": replace(BASE, exposure=0.05, rework=0.01)
}


def dispatch(permit, observed, capacity, deadlines, reversible, trace=False):
    """Dispatch before reading the current block's outcome; all paths evolve in parallel."""
    n, blocks = permit.shape
    assert observed.shape == (n, blocks)
    remaining = np.tile(DURATION, (n, 1))
    active = np.zeros_like(remaining, dtype=bool)
    finish = np.full_like(remaining, -1)
    busy = np.zeros(n, dtype=int)
    cancellations, starts, exposure = (busy.copy() for _ in range(3))
    priority = sorted(range(len(TASK)), key=lambda j: (deadlines[j], -DURATION[j], j))
    audit = []
    for k in range(blocks):
        allowed = permit[:, k]
        ready = remaining > 0
        for j, predecessors in enumerate(PRED):
            for predecessor in predecessors:
                ready[:, j] &= remaining[:, predecessor] == 0
        if reversible:
            interrupted = active & SENSITIVE & ~allowed[:, None]
            cancellations += interrupted.sum(axis=1)
            active &= ~interrupted
        slots = capacity - active.sum(axis=1)
        for j in priority:
            begin = (slots > 0) & ready[:, j] & ~active[:, j]
            if SENSITIVE[j]:
                begin &= allowed
            active[:, j] |= begin
            slots -= begin
            starts += begin
        assert np.all(slots >= 0)
        if trace:
            audit.append(active.copy())
        # Deliberately read y_k after both continuation and start decisions are made.
        exposed = active & SENSITIVE & observed[:, k, None]
        busy += active.sum(axis=1)
        exposure += exposed.sum(axis=1)
        remaining -= active & ~exposed
        just_finished = active & (remaining == 0)
        finish[just_finished] = k + 1
        active &= ~just_finished
    effective_finish = np.where(finish == -1, blocks, finish)
    stats = pd.DataFrame({
        "completed": (remaining == 0).sum(axis=1),
        "remaining_task_blocks": remaining.sum(axis=1),
        "deadline_misses": ((finish == -1) | (finish > deadlines)).sum(axis=1),
        "tardiness": np.maximum(effective_finish - deadlines, 0).sum(axis=1),
        "makespan": effective_finish.max(axis=1),
        "idle_blocks": capacity * blocks - busy,
        "busy_blocks": busy, "starts": starts, "cancellations": cancellations,
        "mismatch_blocks": exposure
    })
    assert np.all(stats.busy_blocks == DURATION.sum() - stats.remaining_task_blocks + exposure)
    assert np.all(stats.busy_blocks + stats.idle_blocks == blocks * capacity)
    return stats, finish, audit


def dry_deadlines(capacity, slack=1.5):
    dry = np.zeros((1, HORIZON), dtype=bool)
    _, finish, _ = dispatch(~dry, dry, capacity, np.zeros(len(TASK), int), False)
    assert np.all(finish > 0)
    return finish[0], np.rint(slack * finish[0]).astype(int)


def check_transition():
    for cap in (1, 2):
        _, deadlines = dry_deadlines(cap)
        rng = np.random.default_rng(61128)
        permit = rng.random((8, HORIZON)) > 0.25
        obs = rng.random(permit.shape) < 0.25
        _, _, baseline = dispatch(permit, obs, cap, deadlines, True, True)
        for k in (0, 1, 9, 19, 39, 59):
            new_p, new_y = permit.copy(), obs.copy()
            new_p[:, k+1:] = ~new_p[:, k+1:]
            new_y[:, k:] = ~new_y[:, k:]
            _, _, test = dispatch(new_p, new_y, cap, deadlines, True, True)
            assert np.array_equal(np.array(baseline[:k+1]), np.array(test[:k+1]))
        assert all(np.all(a.sum(axis=1) <= cap) for a in baseline)


def read_epochs(path):
    cols = ["station_id", "epoch", "run_issue", "decision_margin_hours",
            "split", "block_max_L12", "L12_thr12.0", "lead_L12"]
    x = pd.read_csv(path, usecols=cols).sort_values(["station_id", "epoch"])
    for name in ["epoch", "run_issue"]:
        x[name] = pd.to_datetime(x[name], utc=True)
    assert not x.duplicated(["station_id", "epoch"]).any()
    age = (x.epoch - x.run_issue).dt.total_seconds() / 3600
    assert (age >= 4).all() and np.allclose(age, x.decision_margin_hours)
    assert x["L12_thr12.0"].isin([0, 1]).all() and np.isfinite(x.block_max_L12).all()
    return x


def assemble(frame, label):
    subset = frame[(frame.split == label) & frame.epoch.dt.hour.isin([0, 12])]
    matrices = {key: [] for key in ("x", "p", "p_lead", "y")}
    keys = []
    for station, group in subset.groupby("station_id", sort=True):
        hours = group.epoch.to_numpy(dtype="datetime64[h]").astype("int64")
        segments = np.split(np.arange(len(hours)), np.flatnonzero(np.diff(hours) != 12) + 1)
        package_id = 0
        for seg in segments:
            for i in range(0, len(seg)-HORIZON+1, HORIZON):
                segment = seg[i:i+HORIZON]
                assert hours[segment[-1]] - hours[segment[0]] == (HORIZON-1)*12
                keys.append((label, station, package_id, hours[segment[0]]))
                package_id += 1
                for short, col in (("x", "block_max_L12"), ("p", "probability"),
                                   ("p_lead", "lead_probability"), ("y", "L12_thr12.0")):
                    matrices[short].append(group[col].to_numpy()[segment])
    keyframe = pd.DataFrame(keys, columns=["split", "station", "block", "epoch_start_hours"])
    return keyframe, {key: np.stack(rows) for key, rows in matrices.items()}


def actions(data, table):
    signals = {"off": np.ones_like(data["x"], dtype=bool)}
    for g in GUST:
        signals[f"g{g}"] = data["x"] <= g
    for q in PROB:
        signals[f"p{q}"] = data["p"] < q
        signals[f"l{q}"] = data["p_lead"] < q
    for name, boundary in table.items():
        signals[name] = data["x"] < boundary
    return signals


def prices(stats, t, mode):
    a = stats.copy()
    a["cost_idle"] = t.idle * a.idle_blocks
    a["cost_cancel"] = t.cancel * a.cancellations if mode == "charged" else 0.
    a["cost_tardy"] = t.late * a.tardiness
    a["cost_mismatch"] = t.exposure * a.mismatch_blocks
    a["cost_restart"] = t.rework * a.mismatch_blocks
    a["cost"] = sum(a[col] for col in ("cost_idle","cost_cancel","cost_tardy","cost_mismatch","cost_restart"))
    a["cost_if_released_on_completion"] = a.cost - t.idle * t.cranes * (HORIZON - a.makespan)
    return a


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--partial-cal-keys", type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    check_transition()
    oldpath = args.original / "outputs/epochs_multi3.csv"
    laterpath = args.original / "outputs/epochs_holdout.csv"
    x = read_epochs(oldpath)
    later = read_epochs(laterpath).assign(split="LATER")
    first_cal = x.loc[x.split == "CAL", "epoch"].min()
    fit = x[(x.split == "FIT") & ((x.epoch + pd.Timedelta(hours=12)) <= first_cal)]
    model = BinnedCalibrator().fit(fit.block_max_L12, fit["L12_thr12.0"])
    leads = {lead: BinnedCalibrator().fit(group.block_max_L12, group["L12_thr12.0"])
             for lead, group in fit.groupby("lead_L12")}
    all_data = pd.concat([x, later], ignore_index=True)
    all_data["probability"] = model.predict(all_data.block_max_L12)
    for lead, idx in all_data.groupby("lead_L12").groups.items():
        all_data.loc[idx, "lead_probability"] = leads[lead].predict(all_data.loc[idx, "block_max_L12"])
    assert all_data.lead_probability.notna().all()
    # Pooled adjacent bins give a monotone step. A threshold crossing is at a bin edge.
    mapping = []
    for q in PROB:
        crossing = np.flatnonzero(model.bin_prob >= q)
        if len(crossing) == 0:
            edge = np.inf
        elif crossing[0] == 0:
            edge = -np.inf
        else:
            edge = model.bin_edges[crossing[0]]
        mismatch = int(((all_data.block_max_L12 < edge) != (all_data.probability < q)).sum())
        assert mismatch == 0
        mapping.append((q, edge, len(all_data), mismatch))
    pd.DataFrame(mapping, columns=["probability_cutoff","raw_strict_cutoff","epochs_checked","disagreements"]).to_csv(
        args.out / "matched_triggers.csv",index=False)
    # Every nontrivial cut between distinct FIT probability levels, shared by both representations.
    boundary = {f"e{j}": float(model.bin_edges[j]) for j in range(1,len(model.bin_prob))
                if model.bin_prob[j] > model.bin_prob[j-1]}
    for j in range(1,len(model.bin_prob)):
        if f"e{j}" in boundary:
            assert np.array_equal(all_data.block_max_L12 < boundary[f"e{j}"], all_data.probability < model.bin_prob[j])
    keys = {}
    stacks = {}
    for group in ("CAL","TEST","LATER"):
        keys[group], stacks[group] = assemble(all_data,group)
    assert min(keys["TEST"].epoch_start_hours) >= max(keys["CAL"].epoch_start_hours) + 12*HORIZON
    assert min(keys["LATER"].epoch_start_hours) >= max(keys["TEST"].epoch_start_hours) + 12*HORIZON
    candidates = {
        "no_weather": ("charged", ["off"]),
        "operating_limit": ("charged", ["g12"]),
        "tuned_threshold": ("charged", ["off"] + [f"g{g}" for g in GUST]),
        "calibrated": ("charged", ["off"] + [f"p{q}" for q in PROB]),
        "calibrated_by_lead": ("charged", ["off"] + [f"l{q}" for q in PROB]),
        "calibrated_static": ("static", ["off"] + [f"p{q}" for q in PROB]),
        "calibrated_rolling_free": ("free", ["off"] + [f"p{q}" for q in PROB]),
        "matched_grid": ("charged", ["off"] + list(boundary)),
        "calibrated_forced": ("charged", [f"p{q}" for q in PROB]),
        "tuned_threshold_forced": ("charged", [f"g{g}" for g in GUST]),
    }
    bank = {}
    for cap in (1,2):
        _, due = dry_deadlines(cap)
        for group in keys:
            all_signals = actions(stacks[group], boundary)
            cache = {}
            for mode, menu in candidates.values():
                reversible = mode != "static"
                for name in menu:
                    sig = all_signals[name]
                    cache_key = (reversible, sig.tobytes())
                    if cache_key not in cache:
                        stats, _, _ = dispatch(sig, stacks[group]["y"].astype(bool), cap, due, reversible)
                        cache[cache_key] = stats
                    bank[(cap,group,reversible,name)] = cache[cache_key]
    full_cal = np.ones(len(keys["CAL"]), dtype=bool)
    if args.partial_cal_keys:
        partial = pd.read_csv(args.partial_cal_keys)[["station", "epoch_start_hours"]].drop_duplicates()
        key_cols = ["station","epoch_start_hours"]
        full_cal = ~pd.MultiIndex.from_frame(keys["CAL"][key_cols]).isin(pd.MultiIndex.from_frame(partial))
        assert full_cal.sum() == len(full_cal) - len(partial)
    selected, tuning, selected_settings, robustness = [], [], {}, []
    for scen, t in TARIFF.items():
        for controller, (mode, menu) in candidates.items():
            cal_scores = {}
            for option in menu:
                stats = bank[(t.cranes,"CAL",mode != "static",option)]
                score = float(prices(stats,t,mode).cost.mean())
                tuning.append((scen,controller,option,boundary.get(option,np.nan),score))
                cal_scores[option] = score
            best = min(menu, key=cal_scores.get)
            selected_settings[(scen,controller)] = best
            for sensitivity in ("release_at_finish", "residual_work_penalty", "complete_forecasts_in_cal"):
                if sensitivity == "complete_forecasts_in_cal" and not args.partial_cal_keys:
                    continue
                def sensitivity_cost(split, option):
                    scored = prices(bank[(t.cranes,split,mode != "static",option)], t, mode)
                    if sensitivity == "release_at_finish":
                        return scored.cost_if_released_on_completion.mean()
                    if sensitivity == "residual_work_penalty":
                        return (scored.cost + scored.remaining_task_blocks).mean()
                    if split == "CAL":
                        return scored.loc[full_cal, "cost"].mean()
                    return scored.cost.mean()
                alternative = min(menu, key=lambda opt: sensitivity_cost("CAL",opt))
                for split in ("CAL","TEST","LATER"):
                    score = sensitivity_cost(split,alternative)
                    robustness.append((sensitivity,scen,controller,split,best,alternative,score,
                                       score-sensitivity_cost(split,"off")))
            for split in ("TEST","LATER"):
                s = prices(bank[(t.cranes,split,mode != "static",best)], t, mode)
                s = pd.concat([keys[split],s],axis=1)
                selected.append(s.assign(scenario=scen,controller=controller,tuned_param=best,
                                         cal_mean=cal_scores[best]))
    runs = pd.concat(selected,ignore_index=True)
    runs.to_csv(args.out / "selected_runs.csv",index=False,float_format="%.12g")
    metrics = ["cost","cal_mean","cost_idle","cost_cancel","cost_tardy","cost_mismatch","cost_restart","cancellations",
               "mismatch_blocks","tardiness","idle_blocks","completed","remaining_task_blocks","cost_if_released_on_completion"]
    runs.groupby(["split","scenario","controller","tuned_param"])[metrics].mean().to_csv(args.out/"scenario_means.csv")
    tc = pd.DataFrame(tuning,columns=["scenario","controller","option","strict_gust_cutoff_for_matched_grid","cal_mean"])
    tc["selected"] = [selected_settings[(s,c)] == o for s,c,o in zip(tc.scenario,tc.controller,tc.option)]
    tc.to_csv(args.out/"calibration_candidates.csv",index=False)
    pd.DataFrame(robustness, columns=["sensitivity","scenario","controller","split","primary_option",
                                      "alternative_option","mean_cost","minus_no_weather"]).to_csv(
                                          args.out/"robustness.csv",index=False)
    # For fixed dispatch, actions do not depend on tariff. Preserve all per-package terms of affine response.
    sens = []
    per_package = []
    for controller in ("calibrated","tuned_threshold","matched_grid"):
        mode, menu = candidates[controller]
        lines = {}
        for split in ("CAL","TEST","LATER"):
            for option in menu:
                s = prices(bank[(1,split,True,option)], replace(BASE,cancel=0.),mode)
                lines[(split,option)] = (s.cost.mean(),s.cancellations.mean())
                per_package.append(pd.concat([keys[split],s[["cost","cancellations"]]],axis=1).assign(
                    controller=controller,option=option).rename(columns={"cost":"intercept"}))
        fixed = selected_settings[("base",controller)]
        for charge in np.arange(0,16.001,.25):
            def mean_cost(split, option):
                a,b = lines[(split,option)]
                return a + b*charge
            retuned = min(menu,key=lambda option: mean_cost("CAL",option))
            for split in ("CAL","TEST","LATER"):
                for selection, option in (("fixed_at_base",fixed),("retuned_on_cal",retuned)):
                    sens.append((split,controller,selection,charge,option,mean_cost(split,option),
                                 mean_cost(split,option)-mean_cost(split,"off"),*lines[(split,option)]))
    pd.DataFrame(sens,columns=["split","controller","selection","cancel_charge","option","mean_cost","minus_no_weather",
                               "intercept","cancellations"]).to_csv(args.out/"cancellation_sensitivity.csv",index=False)
    pd.concat(per_package).to_csv(args.out/"affine_package_costs.csv.gz",index=False)
    dry = {cap: [arr.tolist() for arr in dry_deadlines(cap)] for cap in (1,2)}
    audit = {"data_files": {p.name:digest(p) for p in (oldpath,laterpath)},
             "fit_rows":len(fit),"fit_boundary_excluded":int((x.split=="FIT").sum())-len(fit),
             "fully_checked_rows":len(all_data),"issue_age_min_hours":float(all_data.decision_margin_hours.min()),
             "issue_age_min_at_package_decisions_hours":float(all_data[all_data.epoch.dt.hour.isin([0,12])].decision_margin_hours.min()),
             "split_packages":{s:len(k) for s,k in keys.items()},"split_stations":{s:int(k.station.nunique()) for s,k in keys.items()},
             "matched_distinct_nontrivial_cutoffs":len(boundary),"dry_finish_then_deadline":dry,
             "parameters": {s:t.__dict__ for s,t in TARIFF.items()}, "grid_edges":boundary,
             "actions_same_if_future_forecasts_and_current_future_observations_changed": True}
    (args.out/"replay_audit.json").write_text(json.dumps(audit,indent=2),encoding="utf-8")
    print(json.dumps(audit,indent=2))


if __name__ == "__main__":
    main()

