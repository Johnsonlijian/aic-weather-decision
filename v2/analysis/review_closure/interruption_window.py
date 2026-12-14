"""Exploratory comparison of which shifts can trigger a paid interruption.
Reassess at each update. Do not change the reservation, withdrawal or retry rules.
Use 12 m/s for both station limits, 15 m/s for all planning screens, and the
same archived information for all policies. Charge 0.5 per canceled booking.
Run after update_only.py with arguments INPUT_ROOT OUTPUT_ANALYSIS.
"""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from update_only import inputs, stats, DURATION, PARENTS, SENSITIVE, DEADLINE
from advance_booking import simulate,load_packages

def scalar(x,y,action,trace=None):
    left=DURATION.tolist()
    finish=[60]*10
    job=None
    tried=False
    idle=fail=withdraw=stop=kept=worked=0
    for k,wind in enumerate(x):
        skip=False
        charge=0
        if job is not None and SENSITIVE[job]:
            at=max(0,start-k)
            slot=wind[at:at+left[job]]
            assert len(slot)==left[job]
            veto=max(slot)>15
            if action=='current' and tried and veto and wind[0]<=15:
                assert at==0 and left[job]>1
                kept+=1
                veto=False
                skip=True
            if action!='honor' and veto:
                charge=1
                stop+=int(tried)
                withdraw+=int(not tried)
                job=None
                tried=False
        if job is None:
            choices=[]
            for i in range(10):
                if left[i]==0 or any(left[j] for j in PARENTS[i]):continue
                for d in range(6-left[i]):
                    if not SENSITIVE[i] or max(wind[d:d+left[i]])<=15:
                        choices.append((d,DEADLINE[i],-DURATION[i],i))
                        break
            if choices:
                off,_,_,job=min(choices)
                start=k+off
        if trace is not None:
            run=job is not None and k>=start
            result='idle' if not run else ('failed' if SENSITIVE[job] and y[k]>12 else 'worked')
            trace.append(dict(rule=action,shift=k+1,now=wind[0],next_shift=wind[1],observed=y[k],fee=charge,
                              task=(job+1 if run else 0),outcome=result))
        if job is None or k<start:
            idle+=1
            continue
        tried=True
        if SENSITIVE[job] and y[k]>12:
            fail+=1
            continue
        worked+=int(skip)
        left[job]-=1
        if not left[job]:
            finish[job]=k+1
            job=None
            tried=False
    assert 60-idle+sum(left)==20+fail
    late=sum(max(0,int(a-b)) for a,b in zip(finish,DEADLINE))
    return dict(fail=fail,idle=idle,late=late,withdraw=withdraw,stop=stop,change=withdraw+stop,
                left=sum(left),final=max(0,finish[-1]-30),kept=kept,worked=worked,
                cents=125*fail+2*idle+30*late+50*(withdraw+stop))

def run(root,analysis):
    d=analysis/'review_closure'
    roster=pd.read_csv(analysis/'uncertainty/package_dates.csv')
    subset=roster[roster.synchronized_disjoint & roster.split.isin(('TEST','LATER'))]
    common=set.intersection(*(set(v.station) for _,v in subset.groupby(['split','epoch_start_hours'])))
    assert len(common)==32
    base=pd.read_csv(d/'stage_packages.csv')
    evidence=[]
    paths=[]
    trace=[]
    check={s:(k,X,Y) for s,k,X,Y,_ in load_packages(root/'outputs',root/'archive',analysis/'uncertainty/package_dates.csv') if s!='CAL'}
    for p,keys,x,y in inputs(root,roster):
        if p=='CAL':continue
        k,a,b=check[p]
        mi=['station','epoch_start_hours']
        ii=pd.MultiIndex.from_frame(k[mi]).get_indexer(pd.MultiIndex.from_frame(keys[mi]))
        assert ii.min()>=0 and len(set(ii))==len(k)
        np.testing.assert_allclose(a[ii],x,rtol=1e-12)
        np.testing.assert_array_equal(b[ii],y>12)
        v={}
        mask=keys.station.isin(common) & keys.synchronized_disjoint
        for rule in ['honor','revise','current']:
            m=v[rule]=pd.DataFrame([scalar(a,b,rule) for a,b in zip(x,y)])
            assert m.left.sum()==0
            alt,log=simulate(a[ii]<=15,b[ii],rule!='honor',trace=True,interrupt_current=rule=='current')
            for field,col in [('fail','exposed_blocks'),('idle','idle_blocks'),('late','tardy_blocks'),('change','cancel'),('withdraw','withdraw_before_work'),('stop','interrupt_after_work'),('left','remaining_blocks')]:
                np.testing.assert_array_equal(alt[col],m[field])
            if rule=='current':
                # Alter observations from the decision onward and forecasts issued later.
                for h in [0,4,15,22,23,35,47,59]:
                    xx,yy=a[ii]<=15,b[ii].copy()
                    xx[:,h+1:]=~xx[:,h+1:]
                    yy[:,h:]=~yy[:,h:]
                    _,new=simulate(xx,yy,True,trace=True,interrupt_current=True)
                    np.testing.assert_array_equal(log[:h+1],new[:h+1])
            if p=='LATER':
                idx,=np.flatnonzero((keys.station==251)&(keys.epoch_start_hours==493020))
                example=scalar(x[idx],y[idx],rule,trace)
                assert example['cents']==dict(honor=1328,revise=1375,current=1255)[rule]
                for r,w in zip(trace[-60:],log[:,idx]):
                    assert r['fee']==w[3] and r['task']==(w[4]+1 if w[6] else 0)
            if rule!='current':
                ref=base[(base.period==p)&(base.policy==rule)].set_index(['station','epoch_start_hours']).loc[pd.MultiIndex.from_frame(keys[['station','epoch_start_hours']])]
                np.testing.assert_allclose(ref.cost*100,m.cents,atol=1e-7)
                for field,col in [('fail','exposed_blocks'),('idle','idle_blocks'),('late','tardy_blocks'),('change','cancel'),('withdraw','withdraw_before_work'),('stop','interrupt_after_work')]:
                    np.testing.assert_array_equal(ref[col],m[field])
            paths.append(pd.concat([keys[['split','station','epoch_start_hours']].assign(rule=rule),m],axis=1))
        for i,j in [('current','revise'),('current','honor'),('revise','honor')]:
            dif=v[i]-v[j]
            delta=dif.cents/100
            assert np.all(dif.cents==123*dif.fail+30*dif.late+50*dif.change)
            groups=keys.epoch_start_hours//720
            loo=[delta[groups!=g].mean() for g in groups.unique()]
            evidence.append(dict(period=p,policy=i,reference=j,n=len(keys),groups=groups.nunique(),
                policy_mean=v[i].cents.mean()/100,reference_mean=v[j].cents.mean()/100,**stats(keys,mask,delta),
                min_drop=min(loo),max_drop=max(loo),cheaper=(delta<0).sum(),dearer=(delta>0).sum(),
                retained=v[i].kept.sum(),progress=v[i].worked.sum(),packages_affected=(v[i].kept>0).sum(),
                failures=dif.fail.sum(),new_late=dif.late.sum(),notices=dif.change.sum(),
                withdrawals=dif.withdraw.sum(),interruptions=dif.stop.sum(),
                delta_late=round(0.3*dif.late.sum(),2),delta_fail_idle=round(1.23*dif.fail.sum(),2),
                delta_fee=dif.change.sum()/2,total=round(delta.sum(),2)))
    pd.concat(paths,ignore_index=True).to_csv(d/'interruption_paths.csv',index=False)
    event=pd.DataFrame(trace)
    assert event.loc[event.fee.eq(1),'shift'].tolist()==[23,24]
    event.to_csv(d/'interruption_trace.csv',index=False,float_format='%.12g')
    summary=pd.DataFrame(evidence)
    summary.to_csv(d/'interruption_window.csv',index=False,float_format='%.12g')
    print(summary.to_string(index=False))
if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))

