"""Recompute the fee comparisons in the paper and replay the within-task example.
Run python fee_comparisons.py SOURCE_ROOT ANALYSIS_ROOT after decision_stages.py,
task_history.py, and the construction of uncertainty/package_dates.csv.
Amounts are in L except for integer hundredths inside the calculation.
"""
from pathlib import Path
import sys
import numpy as np
import pandas as pd

def paired(analysis):
    root=analysis/'review_closure'
    paths=pd.read_csv(root/'stage_packages.csv')
    dates=pd.read_csv(analysis/'uncertainty/package_dates.csv')
    idx=['station','epoch_start_hours']
    dis=dates[(dates.split!='CAL') & dates.synchronized_disjoint]
    common=set.intersection(*(set(g.station) for _,g in dis.groupby(['split','epoch_start_hours'])))
    assert len(common)==32
    estimates=[]; groups=[]
    for period,n,ng in [('TEST',309,7),('LATER',476,11)]:
        x=paths[(paths.period==period)&paths.policy.isin(['revise','honor','blind'])].copy()
        assert x.unfinished_tasks.eq(0).all() and x.remaining_blocks.eq(0).all()
        x['base_cents']=2*x.idle_blocks+30*x.tardy_blocks+125*x.exposed_blocks
        np.testing.assert_allclose(x.base_cents+50*x.cancel,100*x.cost,atol=1.e-8,rtol=0)
        assert x.loc[x.policy!='revise','cancel'].eq(0).all()
        t=x.pivot(index=idx,columns='policy',values='base_cents')
        t['changes']=x[x.policy=='revise'].set_index(idx).cancel
        t['pooled']=t.blind-t.revise
        t['incremental']=t.honor-t.revise
        t['gap']=t.blind-t.honor
        assert len(t)==n and t.notna().all().all() and (t.pooled==t.incremental+t.gap).all()
        m=dis[(dis.split==period)&dis.station.isin(common)].set_index(idx)
        assert len(m)==ng*32
        for scope,u in [('all',t),('disjoint',t.loc[m.index])]:
            v=u.copy()
            v['group']=v.index.get_level_values(1)//720 if scope=='all' else v.index.get_level_values(1)
            aggregates=v.groupby('group')[['pooled','incremental','gap','changes']].sum()
            assert len(aggregates)==ng
            vals=aggregates.to_numpy(dtype=np.int64)
            total=vals.sum(axis=0)
            for group,record in zip(aggregates.index,vals,strict=True):
                groups.append([period,scope,group,*(record[:3]/100),int(record[-1])])
            assert total[-1]>0
            weights=np.random.default_rng(20536).multinomial(ng,np.full(ng,1/ng),20000)
            sim=weights@vals
            assert np.all(sim[:,0]==sim[:,1]+sim[:,2])
            used=sim[sim[:,-1]>0]
            ratios=used[:,:3]/(100*used[:,3:])
            estimate=total[:3]/(100*total[-1])
            lower,upper=np.quantile(ratios,[.025,.975],axis=0)
            for j,key in enumerate(['pooled','incremental','gap']):
                estimates.append([period,scope,key,len(u),ng,int(total[3]),total[j]/100,
                                  estimate[j],lower[j],upper[j],len(used),len(sim)-len(used)])
    prices=pd.DataFrame(estimates,columns=['period','support','quantity','packages','groups','changes','saving_L',
             'per_change_L','q025','q975','usable_draws','no_change_draws'])
    prices.to_csv(root/'fee_comparisons.csv',index=False,float_format='%.12g',lineterminator='\n')
    print(prices.to_string(index=False))
    pd.DataFrame(groups,columns=['period','support','group','combined_L','revision_L','honor_vs_blind_saving_L','changes']).to_csv(
        root/'fee_groups.csv',index=False,lineterminator='\n')

def case(source,analysis):
    root=analysis/'review_closure'
    start=488700
    s=286
    forecasts=pd.read_csv(source/'archive/messages_later.csv.gz',float_precision='round_trip')
    forecasts=forecasts[forecasts.station==s]
    weather=pd.read_csv(source/'outputs/epochs_holdout.csv',usecols=['station_id','epoch','obs_max_gust_L12'])
    obs=weather[weather.station_id==s].copy()
    obs.index=pd.to_datetime(obs.epoch,utc=True).to_numpy(dtype='datetime64[h]').astype('int64')
    assert obs.index.is_unique
    def forecast(issue,first,n):
        times=first+6*np.arange(1,2*n+1)
        selected=forecasts[forecasts.issue_h==issue].set_index('valid_h').loc[times]
        assert selected.index_h.max()<=issue+12 and selected.gust.notna().all()
        return selected.gust.to_numpy().reshape(n,2).max(axis=1)
    # Task 3 can be booked after the first four shifts. Both policies first
    # attempt it on shift 8. Dispatch for the next shift precedes observation.
    for k in (5,6,7):
        t=start+12*(k-1)
        block=forecast(t-12,t,5)
        assert all(block[j:j+3].max()>15 for j in range(3))
    progress=[0,0]; failures=[0,0]; charges=0; log=[]
    for k in range(8,13):
        t=start+12*(k-1)
        current=forecast(t-12,t,5)
        prev=forecast(t-24,t,1)[0]
        assert progress[0]==progress[1] and progress[0]<3
        remaining=3-progress[1]
        veto=bool(current[:remaining].max()>15)
        if veto:
            assert k==9 and current[0]>15 and current[1:remaining+1].max()<=15
            charges+=1
        actual=float(obs.loc[t,'obs_max_gust_L12'])
        actions=[]
        for j,attempt in enumerate((True,not veto)):
            if not attempt:
                actions.append('idle')
            elif actual>12:
                failures[j]+=1
                actions.append('failed')
            else:
                progress[j]+=1
                actions.append('worked')
        log.append([s,start,k,t,t-12,prev,current[0],actual,*actions,int(veto),*progress])
    assert progress==[3,3] and failures==[2,1] and charges==1
    assert [round(el,2) for el in log[1][5:8]]==[14.3,15.13,17.]
    checks=pd.read_csv(root/'task_paths.csv')
    jobs=checks[(checks.station==s)&(checks.epoch_start_hours==start)]
    assert len(jobs)==10
    for name in ['first_attempt','finish']: assert (jobs['honor_'+name]==jobs['revise_'+name]).all()
    task=jobs[jobs.task==3].iloc[0]
    assert (task.honor_first_attempt,task.honor_finish)==(8,12)
    assert (task.honor_exceedances,task.revise_exceedances)==tuple(failures)
    assert task.revise_interruptions==charges==jobs.revise_interruptions.sum()
    assert jobs.revise_withdrawals.sum()==0
    pd.DataFrame(log,columns=['station','epoch_start_hours','shift','decision_utc_hours','issue_utc_hours',
        'previous_forecast_ms','current_forecast_ms','station_max_ms','honor','revise','changes',
        'honor_progress','revise_progress']).to_csv(root/'station286.csv',index=False,float_format='%.10g',lineterminator='\n')
    print('Station 286. Five shifts checked against archived forecasts and observations.')
if __name__=='__main__':
    paired(Path(sys.argv[2]))
    case(Path(sys.argv[1]),Path(sys.argv[2]))

