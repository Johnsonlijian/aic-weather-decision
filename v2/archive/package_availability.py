"""Sensitivity of the central fixed-policy fee crossing to source-availability flags."""
import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"analysis/package"))
from replay import BASE, PROB, BinnedCalibrator, dispatch, dry_deadlines, prices, read_epochs


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("inputs","flags","dates","out"):
        ap.add_argument("--"+key,type=Path,required=True)
    args=ap.parse_args()
    old=read_epochs(args.inputs/"epochs_multi3.csv")
    later=read_epochs(args.inputs/"epochs_holdout.csv").assign(split="LATER")
    data=pd.concat([old,later],ignore_index=True)
    flags=pd.read_csv(args.flags,parse_dates=["epoch"]).assign(limited=1)
    data=data.merge(flags[["split","station_id","epoch","limited"]],on=["split","station_id","epoch"],how="left",validate="one_to_one")
    data["hours"]=data.epoch.to_numpy(dtype="datetime64[h]").astype(int)
    fit=data[(data.split=="FIT") & (data.epoch+pd.Timedelta(hours=12)<=data.loc[data.split=="CAL","epoch"].min())]
    dates=pd.read_csv(args.dates)
    data=data.set_index(["station_id","hours"])
    arrays={}
    for split,group in dates.groupby("split"):
        h=group.epoch_start_hours.to_numpy()[:,None]+np.arange(60)*12
        idx=pd.MultiIndex.from_arrays([np.repeat(group.station.to_numpy(),60),h.ravel()],names=data.index.names)
        records=data.loc[idx]
        arrays[split]=tuple(records[field].to_numpy().reshape(-1,60) for field in ["block_max_L12","L12_thr12.0","limited"])
    _,dues=dry_deadlines(1)
    options=["off"]+[f"p{x}" for x in PROB]
    results=[]
    for label in ["all","complete_on_time_index"]:
        f=fit if label=="all" else fit[fit.limited.isna()]
        model=BinnedCalibrator().fit(f.block_max_L12,f["L12_thr12.0"])
        lines={}
        for split,(x,y,flags) in arrays.items():
            keep=np.ones(len(x),bool) if label=="all" else ~np.isfinite(flags).any(axis=1)
            x,y=x[keep],y[keep].astype(bool)
            p=model.predict(x.ravel()).reshape(x.shape)
            for option in options:
                permit=np.ones_like(p,bool) if option=="off" else p<float(option[1:])
                stats,_,_=dispatch(permit,y,1,dues,True)
                scored=prices(stats,BASE,"charged")
                lines[split,option]=(len(x),scored.cost.mean(),scored.cancellations.mean())
        selected=min(options,key=lambda opt:lines["CAL",opt][1])
        for split in ["CAL","TEST","LATER"]:
            n,cost,b=lines[split,selected]
            d=cost-lines[split,"off"][1]
            results.append(dict(regime=label,split=split,fit_n=len(f),packages=n,selected_base_trigger=selected,
                                delta_at_0_5=d,mean_interruptions=b,delta_at_8=d+7.5*b,
                                crossing=.5-d/b if b else np.nan))
    result=pd.DataFrame(results)
    args.out.mkdir(parents=True,exist_ok=True)
    result.to_csv(args.out/"package_availability.csv",index=False)
    print(result.to_string(index=False))


if __name__=="__main__":
    main()
