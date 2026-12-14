"""One-crane advance reservations using only forecasts available when the reservation is made.

Inputs: archived station/run/valid-time extracts, the two scored epoch tables and package start dates.
The new experiment adds a binding future start, honored or reassessed, to the same one-crane network.
"""
import argparse
from pathlib import Path
import sys
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'package'))
from replay import TASK, DURATION, PRED, SENSITIVE, HORIZON, GUST, dry_deadlines

LOOK=5
DUE=dry_deadlines(1)[1]
ORDER=sorted(range(len(TASK)), key=lambda j:(DUE[j],-DURATION[j],j))
RATE=.5

def as_hour(series):
    return pd.to_datetime(series,utc=True).to_numpy(dtype='datetime64[h]').astype('int64')

def load_packages(inputs,archive,dates):
    dates=pd.read_csv(dates)
    groups=[]
    for pack,table,splits in [('early','epochs_multi3.csv',['CAL','TEST']),('later','epochs_holdout.csv',['LATER'])]:
        weather=pd.read_csv(inputs/table,usecols=['station_id','epoch','run_issue','block_max_L12','L12_thr12.0'])
        weather['epoch_h']=as_hour(weather.epoch)
        weather['issue_h']=as_hour(weather.run_issue)
        weather=weather.set_index(['station_id','epoch_h'])
        samples=pd.read_csv(archive/f'messages_{pack}.csv.gz',float_precision='round_trip')
        samples['lead']=samples.valid_h-samples.issue_h
        assert samples.lead.isin(np.arange(18,73,6)).all()
        assert not samples.duplicated(['station','issue_h','lead']).any()
        gusts=samples.pivot(index=['station','issue_h'],columns='lead',values='gust')
        indices=samples.pivot(index=['station','issue_h'],columns='lead',values='index_h')
        for split in splits:
            keys=dates[dates.split==split].sort_values(['station','epoch_start_hours']).reset_index(drop=True)
            n=len(keys)
            times=keys.epoch_start_hours.to_numpy()[:,None]+12*np.arange(HORIZON)
            stations=np.repeat(keys.station.to_numpy(),HORIZON)
            w=weather.loc[pd.MultiIndex.from_arrays([stations,times.ravel()])]
            issues=w.issue_h.to_numpy()
            assert (times.ravel()-issues==12).all()
            ix=pd.MultiIndex.from_arrays([stations,issues])
            leads=np.arange(18,73,6)
            x=gusts.reindex(index=ix,columns=leads).to_numpy().reshape(n,HORIZON,LOOK,2)
            idx=indices.reindex(index=ix,columns=leads).to_numpy().reshape(x.shape)
            complete=np.isfinite(x).all(axis=(1,2,3)) & np.isfinite(idx).all(axis=(1,2,3))
            ontime=(idx<=times[:,:,None,None]).all(axis=(1,2,3))
            keep=complete & ontime
            future=np.max(x[keep],axis=3)
            outcome=w['L12_thr12.0'].to_numpy(bool).reshape(n,HORIZON)[keep]
            assert np.max(np.abs(future[:,:,0]-w.block_max_L12.to_numpy().reshape(n,HORIZON)[keep]))<1e-8
            record=dict(period=split,total=n,complete_and_timely=int(keep.sum()),incomplete=int((~complete).sum()),
                        late_with_complete_data=int((complete & ~ontime).sum()),stations=keys[keep].station.nunique(),
                        unique_starts=keys[keep].epoch_start_hours.nunique(),
                        latest_index_margin_h=float((times[keep,:,None,None]-idx[keep]).min()))
            groups.append((split,keys[keep].reset_index(drop=True),future,outcome,record))
    return groups

def simulate(allowed,labels,rolling,trace=False,*,allow_future=True,screen_duration=True,revise_before=None,revise_active=None,interrupt_current=False):
    if revise_before is None:
        revise_before = rolling
    if revise_active is None:
        revise_active = rolling
    n,blocks,width=allowed.shape
    assert width==LOOK and labels.shape==(n,blocks)
    remaining=np.tile(DURATION,(n,1))
    finish=np.full_like(remaining,-1)
    row=np.arange(n)
    job=np.full(n,-1)
    due_start=np.full(n,-1)
    attempted=np.zeros(n,bool)
    work=np.zeros(n,int); exposure=work.copy(); cancelled_active=work.copy()
    cancelled_booked=work.copy(); booked_future=work.copy(); bookings=work.copy()
    log=[]
    for k in range(blocks):
        permission=allowed[:,k,:]
        # All update and dispatch choices in this block precede labels[:,k].
        old=job.copy(); old_start=due_start.copy(); started_before=attempted.copy()
        reserved=job>=0
        chosen=np.maximum(job,0)
        offset=np.maximum(due_start-k,0)
        check=reserved & SENSITIVE[chosen]
        # Nominal remaining length includes work repeated after previously realized exceedances.
        if np.any(offset[check]+remaining[row,chosen][check]>width):raise AssertionError('Reservation outside available forecast')
        covered=(np.arange(width)>=offset[:,None]) & (np.arange(width)<(offset+remaining[row,chosen])[:,None])
        may_change = np.where(attempted, revise_active, revise_before)
        veto=may_change & check & np.any(covered & ~permission,axis=1)
        if interrupt_current:
            # Only a post-attempt interruption changes its forecast horizon.
            assert np.all(offset[attempted]==0)
            veto &= ~attempted | ~permission[:,0]
        cancelled_active+=veto & attempted
        cancelled_booked+=veto & ~attempted
        job[veto]=-1; due_start[veto]=-1; attempted[veto]=False
        free=job<0
        # Select the earliest feasible consecutive run. Task priority breaks ties.
        best=np.full(n,width); candidate=np.full(n,-1)
        if free.any():
            for j in ORDER:
                ready=free & (remaining[:,j]>0)
                for pred in PRED[j]:
                    ready &= remaining[:,pred]==0
                if not ready.any():continue
                if not SENSITIVE[j]:
                    starts=np.zeros(n,int)
                else:
                    length=remaining[:,j] if screen_duration else np.ones(n, dtype=int)
                    starts=np.full(n,width)
                    for offset0 in range(width):
                        usable=(offset0+length<=width)
                        for q in range(int(DURATION[j])):
                            if offset0+q<width:
                                usable &= (q>=length) | permission[:,offset0+q]
                        starts=np.where((starts==width) & usable,offset0,starts)
                take=ready & (starts<best)
                best[take]=starts[take]; candidate[take]=j
            add=candidate>=0
            if not allow_future:
                add &= best == 0
            job[add]=candidate[add]; due_start[add]=k+best[add]
            bookings+=add
            booked_future+=add & (best>0)
        run=(job>=0)&(due_start<=k)
        j=np.maximum(job,0)
        if trace:
            log.append(np.column_stack((old,old_start,started_before,veto,job,due_start,run)).copy())
        hit=run & SENSITIVE[j] & labels[:,k]
        progress=run & ~hit
        work+=run; exposure+=hit
        remaining[row[progress],j[progress]]-=1
        attempted|=run
        done=progress & (remaining[row,j]==0)
        finish[row[done],j[done]]=k+1
        job[done]=-1; due_start[done]=-1; attempted[done]=False
    assert (work==DURATION.sum()-remaining.sum(axis=1)+exposure).all()
    assert np.all(work<=blocks)
    late=np.maximum(np.where(finish<0,blocks,finish)-DUE,0).sum(axis=1)
    calls=cancelled_active+cancelled_booked
    idle=blocks-work
    base=.02*idle+.3*late+1.25*exposure
    measures=pd.DataFrame(dict(zero_fee=base,cancel=calls,withdraw_before_work=cancelled_booked,
                               interrupt_after_work=cancelled_active,bookings=bookings,advance_bookings=booked_future,
                               exposed_blocks=exposure,idle_blocks=idle,tardy_blocks=late,
                               unfinished_tasks=(remaining>0).sum(axis=1),remaining_blocks=remaining.sum(axis=1)))
    return measures,np.array(log)

def paired_interval(diff,start,seed=20536):
    groups=pd.DataFrame(dict(d=diff,g=start//720)).groupby('g').d.agg(['size','sum'])
    rng=np.random.default_rng(seed)
    weights=rng.multinomial(len(groups),np.repeat(1/len(groups),len(groups)),size=20000)
    est=(weights@groups['sum'].to_numpy())/(weights@groups['size'].to_numpy())
    return np.quantile(est,[.025,.975])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for v in ('inputs','archive','dates','out'):p.add_argument('--'+v,type=Path,required=True)
    args=p.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    groups=load_packages(args.inputs,args.archive,args.dates)
    support=[]; costs=[]; runs={}; menus=['off']+[f'g{g:g}' for g in GUST]
    for split,keys,forecast,y,audit in groups:
        n=len(keys)
        if n==0:raise ValueError(f'No complete packages in {split}')
        support.append(audit)
        for setting in menus:
            allowed=np.ones_like(forecast,bool) if setting=='off' else forecast<=float(setting[1:])
            for rolling in (False,True):
                mode='rolling' if rolling else 'honor'
                states,_=simulate(allowed,y,rolling)
                states['cost']=states.zero_fee+RATE*states.cancel
                runs[split,mode,setting]=states
                costs.append(dict(period=split,mode=mode,setting=setting,n=n,**states.mean().to_dict()))
        # Verify causal ordering when later run vintages/current and later observations are changed.
        small=forecast[:min(6,n)]<=12
        yy=y[:len(small)]
        _,hist=simulate(small,yy,True,True)
        for k in (0,1,8,25,58):
            for change_issues, change_outcomes in ((True,False),(False,True),(True,True)):
                aa,bb=small.copy(),yy.copy()
                if change_issues:
                    aa[:,k+1:]=~aa[:,k+1:]
                if change_outcomes:
                    bb[:,k:]=~bb[:,k:]
                _,alt=simulate(aa,bb,True,True)
                np.testing.assert_array_equal(hist[:k+1],alt[:k+1])
        dry=np.ones((1,HORIZON,LOOK),bool)
        stats,_=simulate(dry,np.zeros((1,HORIZON),bool),True,True)
        assert stats.iloc[0].idle_blocks==40 and stats.iloc[0].cancel==0 and stats.iloc[0].tardy_blocks==0
    scores=pd.DataFrame(costs);result=[];example=[]
    for mode in ('rolling','honor'):
        selected=min(menus,key=lambda s:runs['CAL',mode,s].cost.mean())
        for period,keys,f,y,_ in groups:
            base=runs[period,'rolling','off'].cost
            sel=runs[period,mode,selected]
            for rule,x in [('no forecast',runs[period,mode,'off']),('selected',sel)]:
                delta=x.cost-base
                lo,hi=paired_interval(delta,keys.epoch_start_hours)
                result.append(dict(period=period,mode=mode,rule=rule,chosen=selected if rule=='selected' else 'off',
                                   n=len(x),mean_cost=x.cost.mean(),delta=delta.mean(),lo=lo,hi=hi,
                                   **x.drop(columns='cost').mean().to_dict()))
            if mode!='rolling' or period!='TEST' or selected=='off':continue
            _,history=simulate(f<=float(selected[1:]),y,True,True)
            # First (in calendar time, then station order) newly scheduled future start
            # subsequently withdrawn before the task's first attempt.
            choices=[]
            for k in range(1,HORIZON):
                before=history[k,:,:]
                valid=(before[:,0]>=0)&(before[:,2]==0)&(before[:,3]==1)&(before[:,1]>=k)
                for i in np.flatnonzero(valid):
                    en=k-1
                    while en>=0 and history[en,i,0]==before[i,0] and history[en,i,3]==0:
                        en-=1
                    if en>=0 and before[i,1]>en and history[en,i,4]==before[i,0]:
                        choices.append((keys.epoch_start_hours.iat[i]+12*k,int(keys.station.iat[i]),i,en,k))
            if choices:
                _,station,i,book,cancel=min(choices)
                job=int(history[cancel,i,0])
                scheduled=int(history[cancel,i,1]); start=int(keys.epoch_start_hours.iat[i])
                for k,act in [(book,'book'),(cancel,'withdraw')]:
                    offset=scheduled-k
                    values=f[i,k,offset:offset+int(DURATION[job])]
                    example.append(dict(period=period,station=station,action=act,task=TASK[job],cutoff=selected,
                                        decision_utc=pd.Timestamp(start+12*k,unit='h',tz='UTC'),
                                        issue_utc=pd.Timestamp(start+12*k-12,unit='h',tz='UTC'),
                                        scheduled_utc=pd.Timestamp(start+12*scheduled,unit='h',tz='UTC'),
                                        forecast_maxima_ms=';'.join(f'{v:.6f}' for v in values)))
    differences=[]
    roll=min(menus,key=lambda v:runs['CAL','rolling',v].cost.mean())
    hold=min(menus,key=lambda v:runs['CAL','honor',v].cost.mean())
    for period,keys,f,y,_ in groups:
        a=runs[period,'rolling',roll]
        for comparator,b in [('no forecast',runs[period,'rolling','off']),('honor reservation',runs[period,'honor',hold])]:
            intercept=(a.zero_fee-b.zero_fee).mean()
            slope=(a.cancel-b.cancel).mean()
            diff=a.cost-b.cost
            lo,hi=paired_interval(diff,keys.epoch_start_hours)
            differences.append(dict(period=period,comparator=comparator,charge=RATE,delta=diff.mean(),lo=lo,hi=hi,
                                    no_fee_difference=intercept,excess_cancel=slope,break_even=-intercept/slope if slope else np.nan,
                                    idle=.02*(a.idle_blocks-b.idle_blocks).mean(),tardy=.3*(a.tardy_blocks-b.tardy_blocks).mean(),
                                    exposure=(a.exposed_blocks-b.exposed_blocks).mean(),rework=.25*(a.exposed_blocks-b.exposed_blocks).mean(),
                                    fee=RATE*slope))
    for name,data in [('advance_support',support),('advance_candidates',costs),('advance_policies',result),('advance_trace',example),('advance_contrasts',differences)]:
        pd.DataFrame(data).to_csv(args.out/f'{name}.csv',index=False,float_format='%.10g')
    print(pd.DataFrame(support).to_string(index=False))
    print(pd.DataFrame(result).query("rule=='selected'")[['period','mode','chosen','mean_cost','delta','lo','hi','advance_bookings','withdraw_before_work','interrupt_after_work']].round(4).to_string(index=False))
    print(example)
if __name__=='__main__':main()
