"""Source-aligned paired window inference, label-boundary checks, spatial transfer and 3h sampling."""
import argparse
from pathlib import Path
import sys
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'package'))
from replay import BinnedCalibrator, dispatch, dry_deadlines, BASE, PROB, prices

LIMITS=(9.,12.,13.,16.5,20.)
RATIOS=(.05,.10,.20,.40,.60)

def calibrate(x,y):
    return BinnedCalibrator().fit(np.asarray(x,float),np.asarray(y,float))

def grid_costs(x,y):
    grid=np.unique(np.quantile(x,np.linspace(0,1,201)))
    actions=np.array([(x>=t).mean() for t in grid])
    misses=np.array([((x<t)&y).mean() for t in grid])
    return {r:grid[np.argmin(r*actions+misses)] for r in RATIOS}

def compare_window(x,y,p,q,r,week):
    raw=x>=q
    prob=p>=r
    e1=r*raw+(~raw & y)
    e2=r*prob+(~prob & y)
    totals=pd.DataFrame(dict(d=e1-e2,week=week)).groupby('week').d.agg(['size','sum'])
    weights=np.random.default_rng(20535).multinomial(len(totals),np.repeat(1/len(totals),len(totals)),size=2000)
    boot=(weights@totals['sum'].values)/(weights@totals['size'].values)
    lo,hi=np.quantile(boot,[.025,.975])
    return dict(r=r,threshold=q,raw_expense=e1.mean(),calibrated_expense=e2.mean(),
                raw_minus_calibrated=(e1-e2).mean(),lo=lo,hi=hi,
                raw_protect=raw.mean(),calibrated_protect=prob.mean(),different_action=(raw!=prob).mean())

def metrics_archive(frozen,later,archive):
    fit=frozen[frozen.split=='FIT'];cal=frozen[frozen.split=='CAL'];test=frozen[frozen.split=='TEST']
    xf=fit.block_max_L12.to_numpy();yf=(fit.obs_max_gust_L12>12).to_numpy()
    model=calibrate(xf,yf)
    cut=grid_costs(cal.block_max_L12.to_numpy(),(cal.obs_max_gust_L12>12).to_numpy())
    out=[];bs=[];tie=[]
    for period,frame in [('TEST',test),('LATER',later)]:
        x=frame.block_max_L12.to_numpy();obs=frame.obs_max_gust_L12.to_numpy()
        y=obs>12;p=model.predict(x);week=(frame.hour-frame.hour.min())//168
        for r in RATIOS:
            out.append(dict(period=period,**compare_window(x,y,p,cut[r],r,week)))
        g=pd.DataFrame(dict(week=week,sq=(p-y)**2,ref=(yf.mean()-y)**2)).groupby('week')[['sq','ref']].sum()
        weight=np.random.default_rng(20535).multinomial(len(g),np.repeat(1/len(g),len(g)),size=2000)
        boot=1-weight@g.sq.to_numpy()/(weight@g.ref.to_numpy())
        bs.append(dict(period=period,n=len(y),weeks=len(g),brier=np.mean((p-y)**2),reference_mse=np.mean((yf.mean()-y)**2),
                       skill=1-g.sq.sum()/g.ref.sum(),low=np.quantile(boot,.025),high=np.quantile(boot,.975)))
        for b in LIMITS:
            for condition,y,d in [('strict',obs>b,x>b),('inclusive',obs>=b,x>=b)]:
                tie.append(dict(period=period,limit=b,condition=condition,n=len(y),events=int(y.sum()),
                                observed_equal=int((obs==b).sum()),forecast_equal=int((x==b).sum()),
                                miss=int((~d&y).sum()),false_alarm=int((d&~y).sum()),hit=int((d&y).sum()),
                                miss_given_event=(~d)[y].mean(),false_given_nonevent=d[~y].mean(),false_among_all=(d&~y).mean()))
    coords=pd.read_csv(archive/'station_grid.csv').set_index('station_id').loc[test.station_id.unique()].copy()
    coords['cell']=coords.grid_latitude.astype(str)+'/'+coords.grid_longitude.astype(str)
    phi=np.deg2rad(coords.latitude);lat=np.deg2rad(coords.grid_latitude)
    dl=np.deg2rad(coords.grid_longitude-coords.longitude)
    coords['distance_km']=12742*np.arcsin(np.sqrt(np.sin((lat-phi)/2)**2+np.cos(lat)*np.cos(phi)*np.sin(dl/2)**2))
    spatial=[]
    for station,g in test.groupby('station_id'):
        train=fit[fit.station_id!=station];local=fit[fit.station_id==station]
        y=(g.obs_max_gust_L12>12).to_numpy();x=g.block_max_L12.to_numpy()
        cell=coords.at[station,'cell']
        outside=fit[~fit.station_id.isin(coords.index[coords.cell.eq(cell)])]
        common_rate=(outside.obs_max_gust_L12>12).mean()
        common_ref=np.mean((common_rate-y)**2)
        for kind,tr in [('other stations',train),('own station',local),('outside grid cell',outside)]:
            if tr.empty or not len(y):continue
            yt=(tr.obs_max_gust_L12>12).to_numpy()
            pred=calibrate(tr.block_max_L12,yt).predict(x)
            score=np.mean((pred-y)**2);frozen_ref=np.mean((yt.mean()-y)**2)
            spatial.append(dict(station=station,cell=cell,fit=kind,n=len(y),events=y.sum(),training_rate=yt.mean(),brier=score,
                                skill_frozen=1-score/frozen_ref,skill_common_fit_reference=1-score/common_ref,
                                skill_test_climate=1-score/np.mean((y.mean()-y)**2)))
    return dict(window_paired=out,window_skill=bs,boundary_windows=tie,spatial_transfer=spatial,
                spatial_support=coords.reset_index().sort_values('station_id').to_dict('records'))

def lag_check(archive):
    ret=[]
    for lag in [4,8]:
        f=pd.read_csv(archive/f'lag{lag}.csv.gz');fit=f[f.split=='FIT'];test=f[f.split=='TEST']
        yf=fit.obs_max_gust_L12.to_numpy()>12;y=test.obs_max_gust_L12.to_numpy()>12
        p=calibrate(fit.block_max_L12,yf).predict(test.block_max_L12)
        for h in (lag,6 if lag==4 else 12):
            ret.append(dict(lag=h,fit_rows=len(fit),test_rows=len(test),brier=np.mean((p-y)**2),
                            bss=1-np.mean((p-y)**2)/np.mean((yf.mean()-y)**2)))
    return ret

def matched_sampling(archive):
    data=pd.read_csv(archive/'matched_sampling.csv.gz')
    train=data.hour < int(pd.Timestamp('2022-01-01',tz='UTC').timestamp()/3600)
    out=[]
    for col in ['gust6','enriched']:
        xt=data.loc[train,col].to_numpy();yt=data.loc[train,'observed'].to_numpy()>12
        candidates=np.unique(np.quantile(xt,np.linspace(0,1,201)))
        tss=np.array([(xt[yt]>t).mean()-(xt[~yt]>t).mean() for t in candidates])
        q=candidates[np.argmax(tss)]
        qc=grid_costs(xt,yt)[.20]
        for name,rows in [('all pairs',data),('evaluation',data.loc[~train])]:
            x=rows[col].to_numpy();y=rows.observed.to_numpy()>12;p=calibrate(xt,yt).predict(x)
            fixed=x>12;tuned=x>q;cost=x>=qc
            out.append(dict(stream=col,population=name,n=len(y),events=int(y.sum()),n_tune=len(xt),
                            mean_max=x.mean(),denser_higher=(rows.enriched>rows.gust6+1e-9).mean(),
                            fixed_miss=(~fixed)[y].mean(),fixed_false=fixed[~y].mean(),tss_cutoff=q,
                            tuned_miss=(~tuned)[y].mean(),tuned_false=tuned[~y].mean(),cost_cutoff=qc,
                            expense=(.2*cost+(~cost & y)).mean(),bss=1-np.mean((p-y)**2)/np.mean((yt.mean()-y)**2)))
    return out

def package_boundaries(frozen,later,dates):
    fit=frozen[(frozen.split=='FIT')&(frozen.hour+12<=frozen.loc[frozen.split=='CAL','hour'].min())]
    d=pd.concat([frozen,later],ignore_index=True).set_index(['station_id','hour'])
    data={}
    for split,g in dates.groupby('split'):
        h=g.epoch_start_hours.to_numpy()[:,None]+12*np.arange(60)
        w=d.loc[pd.MultiIndex.from_arrays([np.repeat(g.station.to_numpy(),60),h.ravel()])]
        data[split]=(w.block_max_L12.to_numpy().reshape(-1,60),w.obs_max_gust_L12.to_numpy().reshape(-1,60))
    results=[]
    for design,target,validation in [('strict','strict','strict'),('same rule; inclusive outcome','strict','inclusive'),
                                      ('inclusive; refit and reselect','inclusive','inclusive')]:
        yfit=(fit.obs_max_gust_L12>=12) if target=='inclusive' else (fit.obs_max_gust_L12>12)
        model=calibrate(fit.block_max_L12,yfit);bank={}
        options=['off']+list(PROB)
        for split,(x,obs) in data.items():
            y=(obs>=12) if validation=='inclusive' else (obs>12)
            prob=model.predict(x.ravel()).reshape(x.shape)
            for q in options:
                allowed=np.ones_like(y) if q=='off' else prob<float(q)
                state,_,_=dispatch(allowed,y,1,dry_deadlines_cache,True)
                bank[split,q]=prices(state,BASE,'charged')
        if design.startswith('same rule'):chosen=.5
        else:chosen=min(options,key=lambda opt:bank['CAL',opt].cost.mean())
        for split in ['CAL','TEST','LATER']:
            sel=bank[split,chosen];blind=bank[split,'off']
            delta=(sel.cost-blind.cost).mean();n=sel.cancellations.mean()
            results.append(dict(design=design,period=split,trigger=chosen,packages=len(sel),cost=sel.cost.mean(),
                                no_weather=blind.cost.mean(),delta_at_half=delta,cancellations=n,
                                break_even=.5-delta/n if n else np.nan))
    return results

dry_deadlines_cache=dry_deadlines(1)[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ('inputs','archive','dates','out'):parser.add_argument('--'+k,type=Path,required=True)
    args=parser.parse_args()
    def read(file):
        v=pd.read_csv(args.inputs/file,usecols=['station_id','epoch','split','block_max_L12','obs_max_gust_L12'])
        v['hour']=pd.to_datetime(v.epoch,utc=True).to_numpy(dtype='datetime64[h]').astype('int64')
        return v
    frozen,later=read('epochs_multi3.csv'),read('epochs_holdout.csv')
    assert (np.mod(pd.concat([frozen,later]).obs_max_gust_L12,1)==0).all()
    out=metrics_archive(frozen,later,args.archive)
    out['sampling_populations']=matched_sampling(args.archive)
    out['lag_sensitivity']=lag_check(args.archive)
    out['boundary_packages']=package_boundaries(frozen,later,pd.read_csv(args.dates))
    for key,values in out.items():
        pd.DataFrame(values).to_csv(args.out/f'{key}.csv',index=False,float_format='%.12g')
    print(pd.DataFrame(out['boundary_packages']).round(4).to_string(index=False))
if __name__=='__main__':main()
