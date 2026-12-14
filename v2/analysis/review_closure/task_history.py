"""Recover task finish dates, retries and lateness independently of the array dispatcher."""
from pathlib import Path
import argparse
import numpy as np
import pandas as pd
from advance_booking import load_packages

# Task numbers are one based. Re-enter the network and milestone dates from the article.
NEED = {1:2,2:2,3:3,4:2,5:2,6:2,7:2,8:2,9:1,10:2}
PRE = {1:(),2:(1,),3:(2,),4:(3,),5:(3,),6:(4,),7:(5,),8:(6,7),9:(8,),10:(9,)}
DUE = dict(enumerate([3,6,10,14,16,20,22,26,27,30],1))
VULNERABLE = {3,4,5,6,7,8,10}
TASKS = ['Mobilization','Ground preparation','Crane erection','Lift A','Lift B','Joint A','Joint B','Lift C','Inspection','Dismantling']
labels = dict(enumerate(TASKS,1))

def one_package(forecasts, obs, can_revise):
    times={k:[] for k in NEED}
    failed=dict.fromkeys(NEED,0)
    closed={}; job=None
    w=dict.fromkeys(NEED,0);i=w.copy()
    def left(k):return NEED[k]-len(times[k])+failed[k]
    def safe(k,d):
        return k not in VULNERABLE or np.all(pred[d:d+left(k)]<=15)
    for t,pred in enumerate(forecasts):
        if job and can_revise and not safe(job, max(0,due-t)):
            if started:i[job]+=1
            else:w[job]+=1
            job=None
        if job is None:
            ready=sorted((k for k in NEED if k not in closed and all(j in closed for j in PRE[k])),
                         key=lambda k:(DUE[k],-NEED[k],k))
            eligible=((t+d,k) for d in range(5) for k in ready if left(k)+d<=5 and safe(k,d))
            due,job=next(eligible,(None,None))
            started=False
        if job is None or due>t:continue
        assert all(closed[k]<=t for k in PRE[job])
        started=True
        times[job].append(t+1)
        if job in VULNERABLE and obs[t]:failed[job]+=1
        if left(job)==0:
            closed[job]=t+1
            job=None
    assert len(closed)==10 and sum(len(q) for q in times.values())==20+sum(failed.values())
    return {k:dict(first_attempt=times[k][0],finish=closed[k],tardy=max(0,closed[k]-DUE[k]),
                   exceedances=failed[k],withdrawals=w[k],interruptions=i[k]) for k in NEED}

def main(args):
    paths=[]
    for period,index,forecast,observed,_ in load_packages(args.inputs,args.archive,args.dates):
        if period=='CAL':continue
        for row,x,y in zip(index.itertuples(),forecast,observed):
            h=one_package(x,y,False)
            r=one_package(x,y,True)
            for k in NEED:
                paths.append(dict(period=period,station=row.station,epoch_start_hours=row.epoch_start_hours,
                    task=k,name=labels[k],deadline=DUE[k],
                    **{'honor_'+j:q for j,q in h[k].items()},**{'revise_'+j:q for j,q in r[k].items()},
                    avoided=h[k]['exceedances']-r[k]['exceedances'],extra_lateness=r[k]['tardy']-h[k]['tardy'],
                    finish_difference=r[k]['finish']-h[k]['finish']))
    frame=pd.DataFrame(paths)
    keys=['period','station','epoch_start_hours']
    check=pd.read_csv(args.out/'stage_packages.csv').query("period != 'CAL'")
    sums=frame.groupby(keys).sum(numeric_only=True).sort_index()
    for mode in ('honor','revise'):
        ref=check.query("policy==@mode").set_index(keys).sort_index()
        assert sums.index.equals(ref.index)
        for field,val in [('tardy','tardy_blocks'),('withdrawals','withdraw_before_work'),
                          ('interruptions','interrupt_after_work'),('exceedances','exposed_blocks')]:
            np.testing.assert_array_equal(sums[mode+'_'+field],ref[val])
        c=ref.exposed_blocks
        np.testing.assert_allclose(ref.cost,(40-c)*.02+c*1.25+ref.tardy_blocks*.30+ref.cancel*.50,atol=1e-9)
    summary=frame.groupby(['period','task','name'],as_index=False).agg(
        packages=('station','size'),honor_late=('honor_tardy','sum'),revise_late=('revise_tardy','sum'),
        extra_late=('extra_lateness','sum'),later_finishes=('finish_difference',lambda v:(v>0).sum()),
        earlier_finishes=('finish_difference',lambda v:(v<0).sum()),net_failures_avoided=('avoided','sum'),
        withdrawals=('revise_withdrawals','sum'),interruptions=('revise_interruptions','sum'))
    out=[]
    for period,g in sums.groupby(level='period'):
        for d in ['all','fewer','equal','more']:
            s=g[dict(all=g.avoided.notna(),fewer=g.avoided>0,equal=g.avoided==0,more=g.avoided<0)[d]]
            direct=-1.23*s.avoided
            late=.30*s.extra_lateness
            fees=.50*(s.revise_withdrawals+s.revise_interruptions)
            diff=direct+late+fees
            out.append(dict(period=period,failures_after_revision=d,n=len(s),fewer_failed_attempts=s.avoided.sum(),
                 extra_task_shifts_late=s.extra_lateness.sum(),extra_lateness_packages=(s.extra_lateness>0).sum(),
                 cheaper=(diff< -1e-8).sum(),costlier=(diff>1e-8).sum(),weather_and_idle=direct.sum(),
                 late=late.sum(),fees=fees.sum(),cost_change=diff.sum()))
    for data,filename in [(frame,'task_paths'),(summary,'task_totals'),(pd.DataFrame(out),'task_accounting')]:
        data.to_csv(args.out/(filename+'.csv'),float_format='%.12g',index=False,lineterminator='\n')
    print(summary.to_string(index=False))
    print(pd.DataFrame(out).to_string(index=False))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('inputs','archive','dates','out'):p.add_argument('--'+name,type=Path,required=True)
    main(p.parse_args())

