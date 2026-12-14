"""Matched controls for the timing of a crane reservation under successive forecast issues."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
from advance_booking import load_packages, simulate, paired_interval, RATE, GUST
from reservation_check import scalar
from booking_evidence import interval_means

# No advance lock under 'wait'. The same test on the remaining duration is applied at each free shift.
MODES = {
    "blind": {},
    "current": dict(allow_future=False, screen_duration=False),
    "wait": dict(allow_future=False),
    "honor": {},
    "withdraw_only": dict(revise_before=True),
    "interrupt_only": dict(revise_active=True),
    "revise": dict(revise_before=True, revise_active=True),
}
PAIRS = [("current","blind"), ("wait","current"), ("wait","blind"), ("honor","wait"),
         ("honor","blind"), ("revise","honor"), ("revise","blind"),
         ("withdraw_only","honor"), ("interrupt_only","honor"),
         ("revise","withdraw_only"), ("revise","interrupt_only")]
COMPONENTS = ["idle","late","exposure","rework","fees"]

def replay(x, y, mode, threshold, check=False):
    options=MODES[mode]
    if mode=="blind":
        threshold=np.inf
    obs, history=simulate(x<=threshold,y,False,trace=check,**options)
    if check:
        separate=np.asarray([scalar(v,w,threshold,False,**options) for v,w in zip(x,y)])
        actual=obs[["withdraw_before_work","interrupt_after_work","advance_bookings","bookings",
                    "idle_blocks","exposed_blocks","tardy_blocks","remaining_blocks","unfinished_tasks"]].to_numpy().copy()
        actual[:,4]=60-actual[:,4]
        np.testing.assert_array_equal(actual,separate)
        # Change current and all subsequent observations and only subsequent cycles.
        for k in (0,3,17,44,59):
            f=(x[:8]<=threshold).copy()
            f[:,k+1:]=~f[:,k+1:]
            g=y[:8].copy()
            g[:,k:]=~g[:,k:]
            _, alt=simulate(f,g,False,trace=True,**options)
            np.testing.assert_array_equal(history[:k+1,:8],alt[:k+1])
    obs["idle"]=.02*obs.idle_blocks
    obs["late"]=.30*obs.tardy_blocks
    obs["exposure"]=obs.exposed_blocks
    obs["rework"]=.25*obs.exposed_blocks
    obs["fees"]=RATE*obs.cancel
    obs["cost"]=obs.zero_fee+obs.fees
    np.testing.assert_allclose(obs.cost,obs[COMPONENTS].sum(axis=1))
    return obs

def main(args):
    groups=load_packages(args.inputs,args.archive,args.dates)
    starts=pd.read_csv(args.dates)
    sync=starts[starts.synchronized_disjoint & starts.split.isin(["TEST","LATER"])]
    stations=set.intersection(*[set(g.station) for _,g in sync.groupby(["split","epoch_start_hours"])])
    assert len(stations)==32
    settings=[np.inf,*map(float,GUST)]
    tuning=[]; contrasts=[]; packages=[]; scores=[]; best={}
    for split,keys,x,y,_ in groups:
        results={}
        for mode in MODES:
            if split=="CAL":
                choices=settings[:1] if mode=="blind" else settings
                loss=[float(replay(x,y,mode,v).cost.mean()) for v in choices]
                best[mode]=choices[int(np.argmin(loss))]
                for val,cost in zip(choices,loss):
                    tuning.append((mode,"off" if np.isinf(val) else str(int(val)),len(keys),cost,val==best[mode]))
            fixed=replay(x,y,mode,15,True)
            tuned=replay(x,y,mode,best[mode])
            results[mode]=fixed
            scores.append(dict(period=split,policy=mode,n=len(keys),tuned="off" if np.isinf(best[mode]) else str(int(best[mode])),
                               cost_retuned=tuned.cost.mean(),future_packages=int((fixed.advance_bookings>0).sum()),
                               total_future=int(fixed.advance_bookings.sum()),total_bookings=int(fixed.bookings.sum()),
                               unfinished_packages=int((fixed.remaining_blocks>0).sum()),scalar_matches=len(keys),
                               **fixed.mean().to_dict()))
            packages.append(pd.concat([keys[["station","epoch_start_hours"]].assign(period=split,policy=mode),fixed],axis=1))
        if split=="CAL":
            continue
        shared=keys.synchronized_disjoint & keys.station.isin(stations)
        assert keys.loc[shared].groupby("epoch_start_hours").size().eq(32).all()
        for policy,reference in PAIRS:
            d=results[policy]-results[reference]
            for support,mask in [("all",np.ones(len(d),bool)),("disjoint",shared)]:
                part=d.loc[mask]; dates=keys.loc[mask,"epoch_start_hours"]
                if support=="all":
                    lo,hi=paired_interval(part.cost,dates)
                    n_groups=(dates//720).nunique()
                else:
                    by=part.cost.groupby(dates).mean()
                    _,lo,hi=interval_means(by)
                    n_groups=len(by)
                contrasts.append(dict(period=split,policy=policy,reference=reference,support=support,n=len(part),
                                      groups=n_groups,delta=part.cost.mean(),lo=lo,hi=hi,
                                      cheaper=int((part.cost< -1e-9).sum()),dearer=int((part.cost>1e-9).sum()),
                                      **part[COMPONENTS].mean().to_dict()))
    tables={"stage_costs":pd.DataFrame(scores),"stage_pairs":pd.DataFrame(contrasts),
            "stage_packages":pd.concat(packages,ignore_index=True),
            "stage_tuning":pd.DataFrame(tuning,columns=["policy","trigger","n","cost","selected"])}
    for name,table in tables.items():
        table.to_csv(args.out/(name+".csv"),index=False,float_format="%.12g",lineterminator="\n")
    print("Independent scalar matches:",sum(r["scalar_matches"] for r in scores))
    print(tables["stage_pairs"].query("support=='all'")[["period","policy","reference","delta","lo","hi","cheaper","dearer"]].round(4).to_string(index=False))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("inputs","archive","dates","out"):
        parser.add_argument("--"+key,required=True,type=Path)
    main(parser.parse_args())

