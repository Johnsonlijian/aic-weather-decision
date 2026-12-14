"""Rebuild the window figures and numerical tables from archived epoch records."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(sys.argv[1]).resolve()
sys.dont_write_bytecode = True
sys.path.insert(0, str(SOURCE / "code"))
from calibration import BinnedCalibrator
from analyze_block_decisions import pick_tuned_threshold, tuned_raw_curve
dest = ROOT / "figures"
out = ROOT / "derived"

col=["station_id","epoch","block_max_L12","obs_max_gust_L12","split"]
base=pd.read_csv(SOURCE/"outputs/epochs_multi3.csv",usecols=col)
later=pd.read_csv(SOURCE/"outputs/epochs_holdout.csv",usecols=col)
fit=base.loc[base.split=="FIT"]; tune=base.loc[base.split=="CAL"]; test=base.loc[base.split=="TEST"]
print("counts",[(len(x),x.station_id.nunique()) for x in (fit,tune,test,later)])
records=[]; detectors=[]; rel=[]; monthly=[]
for b in [9.,12.,13.,16.5,20.]:
    X=lambda df:df.block_max_L12.to_numpy()
    Y=lambda df:df.obs_max_gust_L12.to_numpy()>b
    mod=BinnedCalibrator().fit(X(fit),Y(fit))
    curve=tuned_raw_curve(X(tune),Y(tune))
    for period,df in [("First",test),("Later",later)]:
        x=X(df); y=Y(df); p=mod.predict(x); s=y.mean(); fixed=x>b
        detectors.append([b,period,len(x),int(y.sum()),s,fixed.mean(),(1-fixed[y]).mean(),fixed[~y].mean(),(fixed&~y).mean()])
        if b==12:
            for idx in range(10):
                good=np.minimum((p*10).astype(int),9)==idx
                if good.any():rel.append([period,p[good].mean(),y[good].mean(),good.sum()])
            for mon, inds in pd.Series(np.arange(len(df))).groupby(df.epoch.str.slice(0,7).to_numpy()):
                ix=inds.to_numpy()
                monthly.append([period,mon,len(ix),y[ix].mean(),1-np.square(y[ix]-p[ix]).sum()/np.square(y[ix]-Y(fit).mean()).sum()])
        if b in [12,20]:
            for r in np.arange(1,100)/100:
                t=pick_tuned_threshold(curve,r)
                reference=min(r,s); perfect=r*s
                for pol,act in [("Fixed limit",fixed),("Tuned gust",x>=t),("Calibrated",p>=r)]:
                    cost=(r*act+(~act&y)).mean()
                    records.append([b,period,round(r,2),pol,t,act.mean(),cost,(reference-cost)/(reference-perfect)])
D=pd.DataFrame(detectors,columns=["limit","period","n","events","event_rate","action","miss_event","false_nonevent","false_all"])
R=pd.DataFrame(records,columns=["limit","period","r","policy","raw_cut","protect","expense","value"])
L=pd.DataFrame(rel,columns=["period","forecast","observed","n"])
M=pd.DataFrame(monthly,columns=["period","month","n","event_rate","bss"])
for name,df in [("detectors",D),("economic_value",R),("reliability",L),("months",M)]:df.to_csv(out/f"{name}.csv",index=False)

from journal_figures import design, verification, performance, transfer
design()
verification()
performance()
transfer()
