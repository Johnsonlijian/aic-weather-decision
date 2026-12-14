"""Rebuild window verification, costs, monthly stability and boundary sensitivity.

Usage: python window_replay.py --data PATH_TO_ORIGINAL_OUTPUTS --out DIRECTORY
Reads only two frozen, station/epoch-level tables. FIXED defines the archived
operating limits. Ties follow the submitted definitions for each controller.
"""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
from submitted_calibration import BinnedCalibrator

FIXED = (9., 12., 13., 16.5, 20.)
RATIOS = (.05, .10, .20, .40)

def score(frame, limit, model, raw_cutoffs, fit_rate, sample):
    gust = frame.block_max_L12.to_numpy()
    y = frame.obs_max_gust_L12.to_numpy() > limit
    p = model.predict(gust)
    design = gust > limit
    rate = y.mean()
    for value in [float(frame[f"L12_thr{limit}"].sum())]:
        assert value == y.sum()
    bs = np.mean((p - y)**2)
    clim = np.mean((fit_rate - y)**2)
    stat = dict(sample=sample, limit=limit, n=len(y), events=y.sum(), event_rate=rate,
                hit=(design & y).sum(), miss=(~design & y).sum(), false_alarm=(design & ~y).sum(),
                correct_negative=(~design & ~y).sum(), trigger_rate=design.mean(),
                miss_given_event=(~design)[y].mean() if y.any() else np.nan,
                false_given_nonevent=design[~y].mean(), false_among_all=(design & ~y).mean(),
                fit_event_rate=fit_rate, brier=bs, brier_skill=1-bs/clim, mean_probability=p.mean())
    costs=[]
    for r,t in raw_cutoffs.items():
        reference=min(r,rate)
        perfect=r*rate
        for rule,taken in [('calibrated',p>=r),('tuned_raw',gust>=t),('operating_limit',design)]:
            e=(taken*r+(~taken & y)).mean()
            costs.append(dict(sample=sample,limit=limit,ratio=r,rule=rule,raw_cutoff=t if rule=='tuned_raw' else np.nan,
                              mean_expense=e,reference=reference,perfect=perfect,
                              normalization=reference-perfect,rev=(reference-e)/(reference-perfect) if reference>perfect else np.nan))
    return stat,costs

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--data',type=Path,required=True)
    ap.add_argument('--out',type=Path,default=Path(__file__).resolve().parent)
    args=ap.parse_args()
    cols=['epoch','run_issue','station_id','split','block_max_L12','obs_max_gust_L12']+[f'L12_thr{v}' for v in FIXED]
    def read(name):
        frame=pd.read_csv(args.data/name,usecols=cols,parse_dates=['epoch','run_issue'])
        assert not frame.duplicated(['epoch','station_id']).any()
        assert (frame.epoch-frame.run_issue>=pd.Timedelta(hours=4)).all()
        return frame
    initial=read('epochs_multi3.csv')
    later=read('epochs_holdout.csv')
    fit,cal,test=[initial[initial.split==k] for k in ('FIT','CAL','TEST')]
    rows,costs=[],[]
    # A window settling exactly at the boundary uses only the preceding observations.
    for scheme in ['submitted','purged']:
        f,c=fit,cal
        if scheme=='purged':
            f=f[f.epoch+pd.Timedelta(hours=12)<=cal.epoch.min()]
            c=c[c.epoch+pd.Timedelta(hours=12)<=test.epoch.min()]
        for limit in FIXED if scheme=='submitted' else [12.]:
            fx=f.block_max_L12.to_numpy()
            fy=(f.obs_max_gust_L12>limit).to_numpy()
            cx=c.block_max_L12.to_numpy()
            cy=(c.obs_max_gust_L12>limit).to_numpy()
            model=BinnedCalibrator().fit(fx,fy)
            grid=np.unique(np.quantile(cx,np.linspace(0,1,201)))
            loss=[((cx>=t).mean(),((cx<t)&cy).mean()) for t in grid]
            cut={r:grid[np.argmin([r*a+b for a,b in loss])] for r in RATIOS}
            groups=[('TEST',test),('LATER',later)]
            if scheme=='submitted' and limit==12.:
                groups+=list(later.groupby(later.epoch.dt.strftime('%Y-%m')))
            for sample,group in groups:
                stat,detail=score(group,limit,model,cut,fy.mean(),sample)
                rows.append(dict(scheme=scheme,fit_n=len(f),cal_n=len(c),**stat))
                costs.extend(dict(scheme=scheme,**row) for row in detail)
    args.out.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(rows).to_csv(args.out/'window_metrics.csv',index=False)
    pd.DataFrame(costs).to_csv(args.out/'window_expenses.csv',index=False)
if __name__=='__main__':
    main()
