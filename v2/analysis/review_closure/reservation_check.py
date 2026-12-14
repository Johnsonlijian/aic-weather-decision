"""Independent single-package advance booking implementation and tariff/slack checks."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
from advance_booking import load_packages,simulate,TASK,PRED,DURATION,SENSITIVE,DUE,ORDER
from replay import dispatch,dry_deadlines,prices,BASE

def scalar(gust,obs,threshold,revise,*,allow_future=True,screen_duration=True,revise_before=None,revise_active=None):
    if revise_before is None:
        revise_before = revise
    if revise_active is None:
        revise_active = revise
    rem=list(map(int,DURATION));end=[60]*len(rem)
    job=None; planned=None; worked=False
    before=active=advance=registers=busy=mismatches=0
    def fits(j,offset,values):
        if not SENSITIVE[j]:return True
        if offset+rem[j]>len(values):return False
        return all(v<=threshold for v in values[offset:offset+rem[j]])
    for k,curve in enumerate(gust):
        if job is not None and (revise_active if worked else revise_before) and not fits(job,max(planned-k,0),curve):
            if worked:active+=1
            else:before+=1
            job=None;worked=False
        if job is None:
            options=[]
            for j in range(len(rem)):
                if rem[j]==0 or any(rem[q] for q in PRED[j]):continue
                for offset in range(len(curve) if allow_future else 1):
                    usable = fits(j,offset,curve) if screen_duration else (not SENSITIVE[j] or curve[offset]<=threshold)
                    if usable:
                        options.append((offset,int(DUE[j]),-int(DURATION[j]),j))
                        break
            if options:
                offset,_,_,job=min(options)
                planned=k+offset;worked=False;registers+=1;advance+=int(offset>0)
        if job is None or planned>k:continue
        worked=True;busy+=1
        if SENSITIVE[job] and obs[k]:
            mismatches+=1
        else:
            rem[job]-=1
            if not rem[job]:
                end[job]=k+1;job=None;worked=False
    late=sum(max(e-d,0) for e,d in zip(end,DUE))
    return [before,active,advance,registers,busy,mismatches,late,sum(rem),sum(q>0 for q in rem)]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ('inputs','archive','dates','out','matched'):ap.add_argument('--'+k,type=Path,required=True)
    a=ap.parse_args()
    groups=load_packages(a.inputs,a.archive,a.dates)
    valid=[]
    for period,keys,forecast,y,_ in groups:
        for cutoff in (12.,15.,float('inf')):
            for revise in (True,False):
                actual,_=simulate(forecast<=cutoff,y,revise)
                expected=np.asarray([scalar(x,e,cutoff,revise) for x,e in zip(forecast,y)])
                v=actual[['withdraw_before_work','interrupt_after_work','advance_bookings','bookings','idle_blocks','exposed_blocks',
                          'tardy_blocks','remaining_blocks','unfinished_tasks']].to_numpy().copy()
                v[:,4]=60-v[:,4]
                assert np.array_equal(expected,v),(period,cutoff,revise)
                valid.append(dict(period=period,gust='off' if np.isinf(cutoff) else str(cutoff),revise=revise,packages=len(keys),
                                  metrics=len(v[0]),mismatches=int((expected!=v).sum())))
    # Whole original package support for a one-factor deadline sensitivity; retain the fixed base trigger.
    dates=pd.read_csv(a.dates)
    inputs=[]
    for file in ['epochs_multi3.csv','epochs_holdout.csv']:
        t=pd.read_csv(a.inputs/file,usecols=['station_id','epoch','block_max_L12','L12_thr12.0'])
        t['hour']=pd.to_datetime(t.epoch,utc=True).to_numpy(dtype='datetime64[h]').astype('int64')
        inputs.append(t)
    inp=pd.concat(inputs).set_index(['station_id','hour'])
    boundary=pd.read_csv(a.matched).query('probability_cutoff==0.5').raw_strict_cutoff.iloc[0]
    rows=[]
    for period,g in dates.groupby('split'):
        h=g.epoch_start_hours.to_numpy()[:,None]+np.arange(60)*12
        r=inp.loc[pd.MultiIndex.from_arrays([np.repeat(g.station,60),h.ravel()])]
        xx=r.block_max_L12.to_numpy().reshape(-1,60); yy=r['L12_thr12.0'].to_numpy(bool).reshape(-1,60)
        for slack in (1.25,1.5,2.0):
            _,deadlines=dry_deadlines(1,slack)
            sel=prices(dispatch(xx<boundary,yy,1,deadlines,True)[0],BASE,'charged')
            ref=prices(dispatch(np.ones_like(yy),yy,1,deadlines,True)[0],BASE,'charged')
            d=(sel.cost-ref.cost).mean();n=sel.cancellations.mean()
            rows.append(dict(period=period,slack=slack,n=len(g),selected_cost=sel.cost.mean(),blind_cost=ref.cost.mean(),
                             diff=d,withdrawals=n,break_even=.5-d/n))
    pd.DataFrame(valid).to_csv(a.out/'advance_scalar_check.csv',index=False)
    pd.DataFrame(rows).to_csv(a.out/'deadline_sensitivity.csv',index=False,float_format='%.12g')
    print(pd.DataFrame(rows).round(3).to_string(index=False))
if __name__=='__main__':main()
