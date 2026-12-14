"""Describe within-package changes on the paired paths used in Table 8 and S17.

Run with the path to the directory containing task_paths.csv and stage_packages.csv.
All tests use integer hundredths of one reference loss. Groups are formed after
observing both paths. They cannot be used as a rule for choosing packages in advance.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

def summarize(folder):
    keys = ['period','station','epoch_start_hours']
    t = pd.read_csv(folder/'task_paths.csv').sort_values(keys+['task'])
    s = pd.read_csv(folder/'stage_packages.csv')
    assert not t.duplicated(keys+['task']).any()
    assert (t.groupby(keys).task.nunique()==10).all()
    for mode in ['honor','revise']:
        assert (t[mode+'_tardy']==(t[mode+'_finish']-t.deadline).clip(lower=0)).all()
        assert (t[mode+'_first_attempt']<=t[mode+'_finish']).all()
        jobs=t.set_index(keys+['task'])
        a=jobs.xs(8,level='task')
        b=jobs.xs(9,level='task')
        assert (b[mode+'_finish']==a[mode+'_finish']+1).all()
        assert (a[mode+'_tardy']==b[mode+'_tardy']).all()
        assert (b[mode+'_exceedances']==0).all()
    t['same_start']=t.honor_first_attempt==t.revise_first_attempt
    t['same_finish']=t.honor_finish==t.revise_finish
    t['changes']=t.revise_withdrawals+t.revise_interruptions
    f=t.groupby(keys).agg(same_start=('same_start','all'),same_finish=('same_finish','all'),
                          changes=('changes','sum'),avoided=('avoided','sum'),late=('extra_lateness','sum'))
    f['delta']=30*f.late+50*f.changes-123*f.avoided
    def find(name):
        return s.query("policy==@name and period!='CAL'").set_index(keys,verify_integrity=True).sort_index()
    h,r=find('honor'),find('revise')
    assert h.index.equals(f.index) and r.index.equals(f.index)
    assert (h.cancel==0).all() and (r.cancel==f.changes).all()
    assert (r.idle_blocks-h.idle_blocks==f.avoided).all()
    assert (r.tardy_blocks-h.tardy_blocks==f.late).all()
    np.testing.assert_allclose(f.delta,(r.cost-h.cost)*100,atol=1e-8,rtol=0)
    rows=[]
    for period,n in [('TEST',309),('LATER',476)]:
        a=f.loc[period]
        assert len(a)==n
        i=t[(t.period==period)&(t.task==9)]
        b=a[a.changes>0]
        c=b[b.same_start & b.same_finish]
        assert (c.late==0).all()
        rows.append(dict(period=period,packages=n,cheaper=(a.delta<0).sum(),equal=(a.delta==0).sum(),
                    costlier=(a.delta>0).sum(),saved_L=-a.delta.clip(upper=0).sum()/100,
                    extra_L=a.delta.clip(lower=0).sum()/100,net_cost_L=a.delta.sum()/100,
                    charged_packages=len(b),charged_same_starts=len(b[b.same_start]),
                    charged_same_starts_finishes=len(c),changes_same_dates=c.changes.sum(),
                    avoided_same_dates=c.avoided.sum(),fees_same_dates_L=c.changes.sum()/2,
                    net_same_dates_L=c.delta.sum()/100,inspection_later=(i.finish_difference>0).sum(),
                    inspection_more_tardy=(i.extra_lateness>0).sum(),inspection_added_tardiness=i.extra_lateness.sum()))
    return pd.DataFrame(rows)

if __name__=='__main__':
    folder=Path(sys.argv[1])
    out=summarize(folder)
    out.to_csv(folder/'booking_outcomes.csv',index=False,lineterminator='\n')
    print(out.to_string(index=False))
