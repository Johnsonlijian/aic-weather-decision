"""Separate the fee per change from total savings; retain complete period/decision pairing.

Uses frozen decisions and resamples all stations in a shared start group together.
Re-run with --inputs outputs --archive archive --dates analysis/uncertainty/package_dates.csv
--affine analysis/package/affine_package_costs.csv.gz --out analysis/review_closure.
"""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import t as student_t
from advance_booking import load_packages,simulate

KEY=['station','epoch_start_hours']
FEE=.5
DRAWS=20000
SEED=2053529

def interval_means(values):
    values=np.asarray(values)
    margin=student_t.ppf(.975,len(values)-1)*values.std(ddof=1)/np.sqrt(len(values))
    return values.mean(),values.mean()-margin,values.mean()+margin

def group_ratios(frame,which,rng):
    ix=frame.epoch_start_hours.to_numpy()
    groups=ix if which=='balanced_disjoint' else ix//720
    g=frame.groupby(groups)[['gap','changes']].sum()
    totals=g.sum()
    weights=rng.multinomial(len(g),np.full(len(g),1/len(g)),size=DRAWS)
    num,den=(weights@g.to_numpy()).T
    ratios=np.divide(-num,den,out=np.full_like(num,np.nan),where=den>0)
    return -totals.gap/totals.changes,ratios,len(g)

def main(inputs,archive,dates,affine,out):
    src=pd.read_csv(dates);out.mkdir(parents=True,exist_ok=True)
    nonoverlap=src[src.synchronized_disjoint & src.split.isin(['TEST','LATER'])]
    shared=set.intersection(*[set(g.station) for _,g in nonoverlap.groupby(['split','epoch_start_hours'])])
    assert len(shared)==32
    groups=load_packages(inputs,archive,dates)
    fees=pd.read_csv(affine).query("controller=='calibrated' and option in ['off','p0.5']")
    policy=[];cohorts=[];summary=[];dist={};stats={}
    for period,keys,x,y,_ in groups:
        if period=='CAL':continue
        held=keys.merge(nonoverlap.loc[nonoverlap.split.eq(period),KEY].assign(sync=True),on=KEY,how='left',validate='one_to_one')
        keep=held.sync.eq(True)&held.station.isin(shared)
        sub=keys.loc[keep]
        assert sub.groupby('epoch_start_hours').size().eq(32).all() and np.all(np.diff(sorted(sub.epoch_start_hours.unique()))>=720)
        scored={}
        for label,allowed,revise in [('blind',np.ones_like(x,dtype=bool),False),('honor',x<=15,False),('revise',x<=15,True)]:
            sim,_=simulate(allowed,y,revise)
            sim['expense']=sim.zero_fee+FEE*sim.cancel
            scored[label]=sim
        for a,b in [('honor','blind'),('revise','blind'),('revise','honor')]:
            aa,bb=scored[a],scored[b]
            df=keys.assign(gap=(aa.zero_fee-bb.zero_fee).to_numpy(),changes=(aa.cancel-bb.cancel).to_numpy(),diff=(aa.expense-bb.expense).to_numpy())
            for domain,part in [('all',df),('balanced_disjoint',df.loc[keep])]:
                prefix=dict(split=period,comparison=a+'-'+b,support=domain,n=len(part))
                assert np.allclose(part['diff'],part.gap+FEE*part.changes)
                if domain=='balanced_disjoint':
                    by=part.groupby('epoch_start_hours').mean(numeric_only=True)
                    mu,lo,hi=interval_means(by['diff'])
                    for dt,v in by.iterrows():cohorts.append([period,a+'-'+b,int(dt),len(shared),v['diff'],v.gap,v.changes])
                    n=by.shape[0]
                else:
                    from advance_booking import paired_interval
                    lo,hi=paired_interval(part['diff'],part.epoch_start_hours)
                    mu=part['diff'].mean();n=len(np.unique(part.epoch_start_hours//720))
                c=part.changes.mean();gap=part.gap.mean()
                summary.append({**prefix,'time_groups':n,'diff_at_half':mu,'lo':lo,'hi':hi,'nonfee_diff':gap,'excess_changes':c,
                                'crossing':-gap/c if c>0 else np.nan,'saving_at_half':-mu})
            for (_,key),(_,v) in zip(keys.iterrows(),df.iterrows()):
                policy.append([period,key.station,key.epoch_start_hours,a+'-'+b,v.gap,v.changes,v['diff']])
        fr=fees[fees.split.eq(period)]
        ga=fr[fr.option.eq('p0.5')].set_index(KEY).sort_index()
        of=fr[fr.option.eq('off')].set_index(KEY).sort_index()
        assert ga.index.equals(of.index)
        df=keys.merge(pd.DataFrame({'gap':ga.intercept-of.intercept,'changes':ga.cancellations-of.cancellations}).reset_index(),on=KEY,validate='one_to_one')
        for j,(domain,part) in enumerate([('all',df),('balanced_disjoint',df.loc[keep])]):
            point,bs,n=group_ratios(part,domain,np.random.default_rng(SEED+2*j+int(period=='LATER')))
            stats[domain,period]=(point,n,len(part))
            dist[domain,period]=bs
    diff=[]
    for domain in ['all','balanced_disjoint']:
        e,ng,ne=stats[domain,'TEST'];l,lg,nl=stats[domain,'LATER']
        draws=dist[domain,'LATER']-dist[domain,'TEST'];valid=draws[np.isfinite(draws)]
        lo,hi=np.quantile(valid,[.025,.975])
        diff.append([domain,ne,nl,ng,lg,e,l,l-e,lo,hi,len(valid),DRAWS,SEED])
    def write(df,name):
        df.to_csv(out/name,index=False,float_format='%.10g',lineterminator='\n')
    write(pd.DataFrame(policy,columns=['split','station','epoch_start_hours','comparison','nonfee_diff','excess_changes','diff_at_half']),'booking_paired_paths.csv')
    write(pd.DataFrame(cohorts,columns=['split','comparison','epoch_start_hours','common_stations','diff_at_half','nonfee_diff','excess_changes']),'booking_cohorts.csv')
    write(pd.DataFrame(summary),'booking_inference.csv')
    write(pd.DataFrame(diff,columns=['support','early_n','later_n','early_groups','later_groups','early_crossing','later_crossing','later_minus_early','lo','hi','finite_draws','requested_draws','seed']),'crossing_period_contrast.csv')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ['inputs','archive','dates','affine','out']:p.add_argument('--'+key,required=True,type=Path)
    main(**vars(p.parse_args()))

