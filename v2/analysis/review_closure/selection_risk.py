"""Resample calibration-period start blocks and evaluate the resulting chosen policy on fresh test blocks."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd

def block_table(df,menu,c):
    a=df.assign(total=df.intercept+c*df.cancellations).pivot(index=['station','epoch_start_hours'],columns='option',values='total')[menu]
    assert a.notna().all().all()
    groups=a.groupby(a.index.get_level_values('epoch_start_hours')//(24*30))
    return groups.sum().to_numpy(),groups.size().to_numpy(),a.mean().values

def resample(sums,counts,rng,n):
    nb=len(counts)
    weights=rng.multinomial(nb,np.repeat(1/nb,nb),size=n)
    return (weights@sums)/(weights@counts)[:,None]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--affine',required=True,type=Path)
    ap.add_argument('--out',required=True,type=Path)
    args=ap.parse_args()
    data=pd.read_csv(args.affine)
    data=data[data.controller=='calibrated']
    menu=['off']+sorted((v for v in data.option.unique() if v!='off'),key=lambda v:float(v[1:]))
    rng=np.random.default_rng(20537); n=20000
    frequencies=[];contrast=[]
    for fee in (.5,2.,4.,8.):
        cal=block_table(data[data.split=='CAL'],menu,fee)
        selected=int(np.argmin(cal[2]))
        opt=resample(*cal[:2],rng,n).argmin(axis=1)
        for j,name in enumerate(menu):
            frequencies.append(dict(fee=fee,setting=name,selected_on_full_cal=selected==j,
                                    cal_groups=len(cal[1]),draws=n,selected_draws=int((opt==j).sum()),
                                    fraction=(opt==j).mean()))
        for period in ('TEST','LATER'):
            sums,counts,actual=block_table(data[data.split==period],menu,fee)
            draws=resample(sums,counts,rng,n)
            selected_cost=draws[np.arange(n),opt]-draws[:,0]
            conditional=draws[:,selected]-draws[:,0]
            lo,hi=np.quantile(selected_cost,[.025,.975]);cl,ch=np.quantile(conditional,[.025,.975])
            contrast.append(dict(fee=fee,period=period,train_groups=len(cal[1]),test_groups=len(counts),setting=menu[selected],
                                 actual_delta=actual[selected]-actual[0],conditional_lo=cl,conditional_hi=ch,
                                 reselected_mean=selected_cost.mean(),reselected_lo=lo,reselected_hi=hi,
                                 tied_with_no_weather=(np.abs(selected_cost)<1e-12).mean()))
    for name,items in [('selection_frequency',frequencies),('selection_contrasts',contrast)]:
        pd.DataFrame(items).to_csv(args.out/(name+'.csv'),index=False,float_format='%.12g')
    print(pd.DataFrame(contrast).round(3).to_string(index=False))
if __name__=='__main__':main()
