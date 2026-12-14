"""Independent scalar cross-check for the vectorized 12-hour dispatcher."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd


TASKS = [
    (2, (), False), (2, (0,), False), (3, (1,), True), (2, (2,), True),
    (2, (2,), True), (2, (3,), True), (2, (4,), True), (2, (5,6), True),
    (1, (7,), False), (2, (8,), True)
]


def schedule(gusts, weather, threshold, inclusive, crews, due, cancelable):
    remaining = [job[0] for job in TASKS]
    ended, carry = {}, set()
    counts = {"cancellations":0, "starts":0, "busy_blocks":0, "mismatch_blocks":0}
    rank = sorted(range(len(TASKS)), key=lambda j: (due[j], -TASKS[j][0], j))
    for clock,(gust,event) in enumerate(zip(gusts,weather),1):
        allowed = gust <= threshold if inclusive else gust < threshold
        booked = set(carry)
        if cancelable and not allowed:
            for j in carry:
                if TASKS[j][2]:
                    booked.remove(j)
                    counts["cancellations"] += 1
        for j in rank:
            if len(booked) == crews:
                break
            if j in ended or j in booked or not all(pred in ended for pred in TASKS[j][1]):
                continue
            if TASKS[j][2] and not allowed:
                continue
            booked.add(j)
            counts["starts"] += 1
        counts["busy_blocks"] += len(booked)
        for j in booked:
            if TASKS[j][2] and event:
                counts["mismatch_blocks"] += 1
            else:
                remaining[j] -= 1
                if remaining[j] == 0:
                    ended[j] = clock
        carry = booked - ended.keys()
    horizon = len(weather)
    counts["tardiness"] = sum(max(0,ended.get(j,horizon)-due[j]) for j in range(10))
    counts["remaining_task_blocks"] = sum(remaining)
    counts["completed"] = len(ended)
    counts["makespan"] = horizon if len(ended) < 10 else max(ended.values())
    counts["idle_blocks"] = crews*horizon - counts["busy_blocks"]
    return counts


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--original",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    root=args.out
    runs=pd.read_csv(root/"selected_runs.csv")
    audit=json.loads((root/"replay_audit.json").read_text())
    raw={f"p{row.probability_cutoff}":row.raw_strict_cutoff
         for row in pd.read_csv(root/"matched_triggers.csv").itertuples()}
    raw.update(audit["grid_edges"])
    checked=0
    unique_paths=0
    for period,source in (("TEST","epochs_multi3.csv"),("LATER","epochs_holdout.csv")):
        df=pd.read_csv(args.original/"outputs"/source,usecols=["station_id","epoch","block_max_L12","L12_thr12.0"])
        df["epoch"]=pd.to_datetime(df["epoch"],utc=True)
        df=df[df.epoch.dt.hour.isin([0,12])].copy()
        df["hour"]=df.epoch.to_numpy(dtype="datetime64[h]").astype("int64")
        lookup={int(st):g.set_index("hour")[["block_max_L12","L12_thr12.0"]]
                for st,g in df.groupby("station_id")}
        eligible=runs[runs.split.eq(period)&runs.controller.ne("calibrated_by_lead")]
        for (station,start), rows in eligible.groupby(["station","epoch_start_hours"]):
            window=lookup[int(station)].loc[start+12*np.arange(60)].to_numpy()
            cache={}
            for row in rows.itertuples():
                tariff=audit["parameters"][row.scenario]
                cap=tariff["cranes"]
                due=audit["dry_finish_then_deadline"][str(cap)][1]
                opt=row.tuned_param
                inclusive=opt.startswith("g")
                cutoff=(float(opt[1:]) if inclusive else np.inf if opt=="off" else raw[opt])
                cancelable=row.controller!="calibrated_static"
                cachekey=(cutoff,inclusive,cap,cancelable)
                if cachekey not in cache:
                    cache[cachekey]=schedule(window[:,0],window[:,1],cutoff,inclusive,cap,due,cancelable)
                    unique_paths+=1
                counts=cache[cachekey]
                for field,val in counts.items():
                    assert val==getattr(row,field), (period,station,start,row.controller,field)
                cancel_rate=0 if row.controller=="calibrated_rolling_free" else tariff["cancel"]
                cost=(tariff["idle"]*counts["idle_blocks"]+cancel_rate*counts["cancellations"]
                      +tariff["late"]*counts["tardiness"]
                      +(tariff["exposure"]+tariff["rework"])*counts["mismatch_blocks"])
                assert abs(row.cost-cost)<1e-8
                checked+=1
    result={"model":"scalar event loop, with independent eligibility and capacity state",
            "station_packages_scored":int(runs.groupby(["split","station","epoch_start_hours"]).ngroups),
            "controller_scenario_period_rows_checked":checked,"unique_action_replays":unique_paths,
            "checked_fields":["cancellations","starts","busy_blocks","mismatch_blocks","tardiness",
                              "remaining_task_blocks","completed","makespan","idle_blocks","cost"],
            "excluded":"lead-stratified model; independently reconstructed signals cover pooled/raw rules",
            "disagreements":0}
    (root/"scalar_validation.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(result)


if __name__=="__main__":
    main()

