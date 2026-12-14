"""Hold the station and weather fixed while separating deadlines, release and terminal charges."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from replay import BinnedCalibrator,read_epochs,assemble,dispatch,dry_deadlines,prices,PROB,BASE

def main(source,work):
    x=read_epochs(source/'epochs_multi3.csv')
    cut=x[x.split=='CAL'].epoch.min()
    fit=x[(x.split=='FIT') & (x.epoch+pd.Timedelta(hours=12)<=cut)]
    data=pd.concat([x,read_epochs(source/'epochs_holdout.csv').assign(split='LATER')],ignore_index=True)
    model=BinnedCalibrator().fit(fit.block_max_L12,fit['L12_thr12.0'])
    data['probability']=model.predict(data.block_max_L12)
    data['lead_probability']=np.nan  # column required by the common assembler but unused here
    _,due=dry_deadlines(1)
    rows=[]
    for t in ('CAL','TEST','LATER'):
        keys,features=assemble(data,t)
        for q in [np.inf,*PROB]:
            stats,_,_=dispatch(features['p']<q,features['y'].astype(bool),1,due,True)
            cost=prices(stats,BASE,'charged')
            rows.append(dict(period=t,rule=('off' if np.isinf(q) else f'p{q}'),n=len(keys),
                unfinished_blocks=stats.remaining_task_blocks.sum(),fixed=cost.cost.mean(),
                release_only=cost.cost_if_released_on_completion.mean(),
                terminal=(cost.cost+stats.remaining_task_blocks).mean()))
    df=pd.DataFrame(rows)
    for field in ('fixed','terminal'):
        group=df[df.period=='CAL']
        assert group.loc[group[field].idxmin(),'rule']=='p0.5'
    df.to_csv(work/'package/terminal_prices.csv',index=False,float_format='%.12g',lineterminator='\n')
    k=pd.read_csv(work/'contracts/fixed_crossings.csv').query("fold=='primary' and trigger=='p.50' and comparator=='blind'")
    out=[]
    for t in ['TEST','LATER']:
        s=df[df.period==t].set_index('rule')
        by=k[k.split==t].set_index('terms')
        row=dict(period=t)
        for f in ['fixed','release_only','terminal']:
            row[f]=s.at['p0.5',f]-s.at['off',f]
        for f in ['full_nearest','full_ceil','release_ceil_cut','release_ceil_dry']:
            row[f]=by.at[f,'paired_difference']
        np.testing.assert_allclose(row['fixed'],row['full_nearest'],atol=1e-9)
        out.append(row)
    print(pd.DataFrame(out).to_string(index=False))
    pd.DataFrame(out).to_csv(work/'package/settlement_contrasts.csv',index=False,float_format='%.12g',lineterminator='\n')

if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))

