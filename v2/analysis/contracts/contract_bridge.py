"""Crossed tariff and trigger experiments for a fixed ten-task lifting package.

python contract_bridge.py --inputs <directory containing both epoch CSVs> --out <directory>
The physical action path is computed once per unique forecast decision mask and deadline
schedule. Reservation and release tariffs are then applied to precisely the same paths.
"""
import argparse
import hashlib
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from numba import njit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'package'))
from replay import read_epochs, assemble, BinnedCalibrator, GUST, PROB

DUR=np.array([2,2,3,2,2,2,2,2,1,2])
SENS=np.array([0,0,1,1,1,1,1,1,0,1])
P1=np.array([-1,0,1,2,2,3,4,5,7,8])
P2=np.array([-1,-1,-1,-1,-1,-1,-1,6,-1,-1])
NAMES=['full_nearest','full_ceil','release_ceil_cut','release_ceil_dry']
# First pair use the committed 60-shift hire; third and fourth charge actual time on hire.
SCEN={'base':(1,.02,.5,.3,1.,.25),'high':(1,.02,8.,.3,1.,.75),
      'weak':(1,.02,.5,.3,.05,.01),'two':(2,.01,.5,.1,1.,.25)}

@njit
def simulate(flags, weather, capacity, due, order, revise):
    # columns are exposure, interruptions, busy, elapsed, task lateness, protection
    # while alive, unfinished workload. Snapshot before/after hypothetical dry run-out.
    out=np.zeros((len(flags),2,7),np.int32)
    for j in range(len(flags)):
        remaining=DUR.copy()
        active=np.zeros(10,np.int32)
        completed=np.zeros(10,np.int32)
        exposure=withdraw=busy=protect=0
        for k in range(100):
            flag=(k<60 and flags[j,k])
            gust=(k<60 and weather[j,k])
            protect+=int(flag)
            if revise and flag:
                for i in range(10):
                    if active[i] and SENS[i]:
                        active[i]=0
                        withdraw+=1
            slots=capacity-active.sum()
            for i in order:
                if slots==0: break
                if active[i] or remaining[i]==0 or (flag and SENS[i]): continue
                if P1[i]>=0 and completed[P1[i]]==0: continue
                if P2[i]>=0 and completed[P2[i]]==0: continue
                active[i]=1
                slots-=1
            for i in range(10):
                if active[i]:
                    busy+=1
                    if SENS[i] and gust: exposure+=1
                    else: remaining[i]-=1
                    if remaining[i]==0:
                        active[i]=0
                        completed[i]=k+1
            left=remaining.sum()
            if k==59 or left==0:
                late=0
                for i in range(10):
                    finish=completed[i] if completed[i]>0 else k+1
                    late+=max(0,finish-due[i])
                for snapshot in range(2):
                    if (snapshot==0 and k>=60) or (snapshot==1 and left): continue
                    out[j,snapshot,:]=np.array([exposure,withdraw,busy,k+1,late,protect,left])
                if left==0: break
        assert remaining.sum()==0
    return out

def due_dates(cap):
    rem=DUR.copy()
    finish=np.zeros(10,int)
    active=set()
    for k in range(60):
        for i in sorted(range(10),key=lambda i:(-DUR[i],i)):
            if len(active)==cap: break
            if not rem[i] or i in active: continue
            if any(p>=0 and not finish[p] for p in (P1[i],P2[i])): continue
            active.add(i)
        for i in tuple(active):
            rem[i]-=1
            if not rem[i]:
                finish[i]=k+1
                active.remove(i)
        if not any(rem): break
    assert finish[-1]==(20 if cap==1 else 16)
    return finish

def price(count,term,tariff,charged=True):
    cap,idle,fee,late,exp,rew=tariff
    c=count[:,int(term==3),:]
    hired=60 if term<2 else c[:,3]
    return idle*(cap*hired-c[:,2])+charged*fee*c[:,1]+late*c[:,4]+(exp+rew)*c[:,0]

def keyvec(keys,split):
    t=keys.split.to_numpy()==split
    dates=keys.loc[t,'epoch_start_hours'].to_numpy()
    ix=(dates-dates.min())//(24*30)
    _,g=np.unique(ix,return_inverse=True)
    w=np.random.default_rng(20535).multinomial(len(np.unique(g)),np.ones(len(np.unique(g)))/len(np.unique(g)),10000)
    return t,g,w/((w@np.bincount(g))[:,None])

def interval(v,g,w):
    boot=w@np.bincount(g,weights=v)
    return [float(x) for x in np.quantile(boot,[.025,.975])]

def experiment(inputs,out):
    early=read_epochs(inputs/'epochs_multi3.csv')
    later=read_epochs(inputs/'epochs_holdout.csv').assign(split='LATER')
    rows,rank,fees,factor,checks,paths=[],[],[],[],[],[]
    waivers=[]; joint=[]
    for fold in ('primary','forward2024'):
        if fold=='primary':
            allrows=pd.concat([early,later],ignore_index=True)
            splits=['CAL','TEST','LATER']
        else:
            allrows=early[early.epoch.dt.year<=2024].copy()
            allrows['split']=np.where(allrows.epoch.dt.year<2023,'FIT',np.where(allrows.epoch.dt.year==2023,'CAL','FOLD24'))
            splits=['CAL','FOLD24']
        start=allrows.loc[allrows.split=='CAL','epoch'].min()
        fullfit=allrows[allrows.split=='FIT']
        models={}
        for name,fit in [('dated',fullfit),('purged',fullfit[fullfit.epoch+pd.Timedelta(hours=12)<=start])]:
            models[name]=BinnedCalibrator().fit(fit.block_max_L12,fit['L12_thr12.0'])
            checks.append(dict(fold=fold,check='fit_rows_'+name,value=len(fit)))
        frames=[]
        xs=[]; ys=[]
        allrows['probability']=allrows['lead_probability']=0.
        for split in splits:
            keys,data=assemble(allrows,split)
            frames.append(keys);xs.append(data['x']);ys.append(data['y'])
            checks.append(dict(fold=fold,check=split+'_packages',value=len(keys)))
            raw=keys[['station','epoch_start_hours']].to_csv(index=False,lineterminator='\n').encode()
            checks.append(dict(fold=fold,check=split+'_keys_sha256',value=hashlib.sha256(raw).hexdigest()))
        keys=pd.concat(frames,ignore_index=True)
        x=np.concatenate(xs); y=np.concatenate(ys).astype(bool)
        split_masks={s:keyvec(keys,s) for s in splits}
        cal=split_masks['CAL'][0]
        flags={}; associations={};menus={}
        def register(family,value,f):
            sign=hashlib.sha256(np.packbits(f).tobytes()).digest()
            if sign not in flags: flags[sign]=f.copy()
            label=(family,float(value));associations[label]=sign
            return label
        off=register('off',0,np.zeros(x.shape,bool))
        def raw(c):return register('gust',c,x>c)
        rg_sparse=[raw(c) for c in GUST];rg_dense=[raw(c) for c in np.arange(5,25.01,.5)]
        for fitname,model in models.items():
            probs=model.predict(x.ravel()).reshape(x.shape)
            def pp(v): return register(fitname,v,probs>=v)
            pc=[pp(c) for c in PROB]
            exact=[pp(c) for c in sorted(set(model.bin_prob)|{.2})]
            rounded=[pp(c) for c in sorted(set(np.round(model.bin_prob,12))|{.2})]
            menus[fitname]=dict(sparse=(rg_sparse,pc),dense_rounded=(rg_dense,rounded),dense_exact=(rg_dense,exact))
            for q in sorted(set(model.bin_prob)):
                ix=np.flatnonzero(model.bin_prob>=q)[0]
                rawmask=np.ones(x.shape,bool) if ix==0 else x>=model.bin_edges[ix]
                assert np.array_equal(probs>=q,rawmask)
            nm=lambda labels: {associations[l] for l in labels}
            checks.extend(dict(fold=fold,check=fitname+'_'+n,value=v) for n,v in [
                ('unique_exact_protection_masks',len(nm(exact))),('unique_rounded_protection_masks',len(nm(rounded))),
                ('exact_masks_missing_after_rounding',len(nm(exact)-nm(rounded))),
                ('rounded_masks_outside_exact',len(nm(rounded)-nm(exact))),
                ('matched_edge_disagreements',0)])
        selectors={'g12':('gust',12.),'g14':('gust',14.),'g15':('gust',15.),'p.50':('purged',.5),'p.20':('purged',.2),'off':off}
        for cap in (1,2):
            dry=due_dates(cap)
            count_cache={}
            for ceiling in (False,True):
                due=(np.ceil(1.5*dry) if ceiling else np.rint(1.5*dry)).astype(int)
                order=np.array(sorted(range(10),key=lambda i:(due[i],-DUR[i],i)))
                def counts(label,rev=True):
                    sign=associations[label]
                    idx=(ceiling,sign,rev)
                    if idx not in count_cache:
                        count_cache[idx]=simulate(flags[sign],y,cap,due,order,rev)
                    return count_cache[idx]
                for term in ([1,2,3] if ceiling else [0]):
                    for scenario,tar in SCEN.items():
                        if tar[0]!=cap: continue
                        blind=price(counts(off),term,tar)
                        for model_name,sets in menus.items():
                            for menu,(rs,ps) in sets.items():
                                if fold!='primary' and (model_name!='purged' or menu=='dense_rounded'): continue
                                if scenario!='base' and term in [1,2]: continue
                                enrolled=[]
                                for rev in (True,False):
                                    if fold!='primary' and not rev: continue
                                    sel={}
                                    for family,options in [('gust',rs),('prob',ps)]:
                                        # Dated reconstruction uses protection frequency for original dense-menu ties.
                                        legacy=(model_name=='dated' and menu=='dense_rounded')
                                        def score(label):
                                            cc=counts(label,rev)
                                            cost=price(cc,term,tar,rev)
                                            qualifier=cc[cal,int(term==3),5].mean() if legacy else int(label!=off)
                                            return (round(float(cost[cal].mean()),9),qualifier)
                                        pick=min((options+[off] if legacy else [off]+options),key=score)
                                        vals=price(counts(pick,rev),term,tar,rev)
                                        sel[family]=vals
                                        enrolled.append((pick,rev,family,score(pick),vals))
                                        if fold=='primary' and term in [0,3] and family=='prob' and rev:
                                            def freed(label):
                                                cc=counts(label)
                                                value=price(cc,term,tar,False)[cal].mean()
                                                qualifier=cc[cal,int(term==3),5].mean() if legacy else int(label!=off)
                                                return (round(float(value),9),qualifier)
                                            freepick=min((options+[off] if legacy else [off]+options),key=freed)
                                            cost_free=price(counts(freepick),term,tar,False)
                                            fixed_free=price(counts(pick),term,tar,False)
                                            for split,(mask,_,_) in split_masks.items():
                                                delta=(cost_free-vals)[mask].mean()
                                                fee_component=(fixed_free-vals)[mask].mean()
                                                action_component=(cost_free-fixed_free)[mask].mean()
                                                assert abs(delta-fee_component-action_component)<1e-10
                                                waivers.append([model_name,NAMES[term],menu,scenario,split,pick[0],pick[1],freepick[0],freepick[1],delta,fee_component,action_component])
                                        for split,(mask,g,w) in split_masks.items():
                                            rows.append([fold,model_name,NAMES[term],menu,scenario,rev,family,split,
                                                         pick[0],pick[1],mask.sum(),vals[cal].mean(),vals[mask].mean(),(vals-blind)[mask].mean()])
                                    for split,(mask,g,w) in split_masks.items():
                                        v=(sel['gust']-sel['prob'])[mask]
                                        ci=(interval(v,g,w) if scenario=='base' and split!='CAL' and rev and term in [0,3] else [np.nan,np.nan])
                                        rank.append([fold,model_name,NAMES[term],menu,scenario,rev,split,v.mean(),*ci])
                                if fold=='primary' and term in [0,3]:
                                    label,rev,family,_,chosen=min(enrolled,key=lambda entry:entry[3])
                                    for split,(mask,_,_) in split_masks.items():
                                        joint.append([model_name,NAMES[term],menu,scenario,split,family,rev,label[0],label[1],chosen[cal].mean(),chosen[mask].mean(),(chosen-blind)[mask].mean()])
                        if scenario!='base': continue
                        for code,sel in selectors.items():
                            c=counts(sel)
                            b=counts(off)
                            h=counts(sel,False)
                            idx=int(term==3)
                            for split,(m,g,w) in split_masks.items():
                                for comp,other,charged in [('blind',b,True),('hold_same_trigger',h,False)]:
                                    v=(price(c,term,tar)-price(other,term,tar,charged))[m]
                                    withdraw=(c[:,idx,1]-other[:,idx,1]*charged)[m].mean()
                                    cross=tar[2]-v.mean()/withdraw if withdraw>0 else np.nan
                                    fees.append([fold,NAMES[term],split,code,comp,len(v),v.mean(),*interval(v,g,w),withdraw,cross])
                                if split=='CAL' or fold!='primary' or code not in ['g12','p.20','p.50']: continue
                                for label,fee,exp,rew in [('base',.5,1,.25),('fee_only',8,1,.25),('rework_high',.5,1,.75),('high_joint',8,1,.75),('exposure_low',.5,.05,.25),('rework_low',.5,1,.01),('weak_joint',.5,.05,.01)]:
                                    tar2=(cap,.02,fee,.3,exp,rew)
                                    v=(price(c,term,tar2)-price(b,term,tar2))[m]
                                    factor.append([NAMES[term],split,code,label,fee,exp,rew,v.mean(),(c[:,idx,0]-b[:,idx,0])[m].mean(),c[m,idx,1].mean()])
                            if fold=='primary' and term in [0,3]:
                                for i in np.flatnonzero(~cal):
                                    raw=keys.iloc[i]
                                    paths.append([NAMES[term],raw['split'],raw.station,raw.epoch_start_hours,code,*c[i,idx],price(c[i:i+1],term,tar)[0]])
        print(fold,'finished',flush=True)
    out.mkdir(parents=True,exist_ok=True)
    def save(data,headers,file):
        pd.DataFrame(data,columns=headers.split()).to_csv(out/file,index=False,float_format='%.12g',lineterminator='\n')
    save(rows,'fold fit terms menu scenario revise family split chosen_family threshold n tuning_cost mean_cost minus_blind','selected_contracts.csv')
    save(rank,'fold fit terms menu scenario revise split gust_minus_probability ci025 ci975','ranking_contrasts.csv')
    save(fees,'fold terms split trigger comparator n paired_difference ci025 ci975 interruptions_delta fee_crossing','fixed_crossings.csv')
    save(factor,'terms split trigger change fee exposure_price rework_price paired_difference exposures_delta interruptions','one_price.csv')
    save(checks,'fold check value','membership_checks.csv')
    save(paths,'terms split station epoch_start_hours trigger exposure interruptions busy elapsed late protect remaining cost','physical_paths.csv.gz')
    save(waivers,'fit terms menu scenario split paid_family paid_setting free_family free_setting free_minus_paid waived_on_paid_path change_of_dispatch','waiver_components.csv')
    save(joint,'fit terms menu scenario split family revise chosen_family threshold tuning_cost mean_cost minus_blind','joint_choice.csv')

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--inputs',required=True,type=Path);cli.add_argument('--out',required=True,type=Path)
    a=cli.parse_args();experiment(a.inputs,a.out)

