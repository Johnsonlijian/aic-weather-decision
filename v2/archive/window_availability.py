"""Refit, recalibrate and test after excluding partial or late-index 12-hour forecasts."""
import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"analysis/window"))
from window_replay import FIXED, RATIOS, BinnedCalibrator, score


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inputs",type=Path,required=True)
    ap.add_argument("--flags",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    cols=["station_id","epoch","split","block_max_L12","obs_max_gust_L12"]+[f"L12_thr{lim}" for lim in FIXED]
    base=pd.read_csv(args.inputs/"epochs_multi3.csv",usecols=cols)
    later=pd.read_csv(args.inputs/"epochs_holdout.csv",usecols=cols).assign(split="LATER")
    raw=pd.concat([base,later],ignore_index=True)
    flags=pd.read_csv(args.flags)
    lookup=["station_id","epoch","split"]
    assert not flags.duplicated(lookup).any()
    data=raw.merge(flags.assign(exclude=True)[lookup+["exclude"]],on=lookup,how="left",validate="one_to_one")
    assert data["exclude"].notna().sum()==len(flags)
    metrics,costs=[],[]
    for regime,rows in [("all",data),("complete_on_time_index",data[data["exclude"].isna()])]:
        partitions={k:x for k,x in rows.groupby("split")}
        fit,cal=partitions["FIT"],partitions["CAL"]
        for limit in FIXED:
            fy=(fit.obs_max_gust_L12>limit).to_numpy()
            model=BinnedCalibrator().fit(fit.block_max_L12.to_numpy(),fy)
            x=cal.block_max_L12.to_numpy()
            y=(cal.obs_max_gust_L12>limit).to_numpy()
            thresholds=np.unique(np.quantile(x,np.linspace(0,1,201)))
            costs_cal=np.array([[(x>=t).mean(),((x<t)&y).mean()] for t in thresholds])
            cut={r:thresholds[np.argmin(costs_cal[:,0]*r+costs_cal[:,1])] for r in RATIOS}
            for split in ["TEST","LATER"]:
                m,c=score(partitions[split],limit,model,cut,fy.mean(),split)
                metrics.append(dict(regime=regime,fit_n=len(fit),cal_n=len(cal),**m))
                costs.extend(dict(regime=regime,**x) for x in c)
    args.out.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(metrics).to_csv(args.out/"window_availability_metrics.csv",index=False)
    pd.DataFrame(costs).to_csv(args.out/"window_availability_costs.csv",index=False)


if __name__=="__main__":
    main()
