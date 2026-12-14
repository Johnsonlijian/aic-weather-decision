"""Hold the booking rule constant while varying the forecast check on existing slots.

Run from run_reproduction.py as update_only.py ROOT WORK/analysis.
The scheduler and the input assembly here are independent of the two scalar
phase scripts. The dated package roster and as-issued extracts are shared.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t

DURATION = np.array([2, 2, 3, 2, 2, 2, 2, 2, 1, 2])
DEADLINE = np.array([3, 6, 10, 14, 16, 20, 22, 26, 27, 30])
PARENTS = [(), (0,), (1,), (2,), (2,), (3,), (4,), (5, 6), (7,), (8,)]
SENSITIVE = np.array([False, False, True, True, True, True, True, True, False, True])
GRID = [7, 9, 11, 12, 13, 15, 18, 21]


def inputs(root, roster):
    """Reconstruct five forecasts from the ten valid times of one run per decision."""
    for sample, series, periods in [('early', 'multi3', ['CAL','TEST']), ('later','holdout',['LATER'])]:
        records = pd.read_csv(root/'archive'/f'messages_{sample}.csv.gz', float_precision='round_trip')
        records = records.set_index(['station','issue_h','valid_h'], verify_integrity=True)
        weather = pd.read_csv(root/'outputs'/f'epochs_{series}.csv', usecols=['station_id','epoch','obs_max_gust_L12'])
        weather['hour'] = pd.to_datetime(weather.epoch,utc=True).astype('int64') // 3600000000000
        observations = weather.set_index(['station_id','hour'], verify_integrity=True).obs_max_gust_L12
        for period in periods:
            keys = roster.loc[roster.split == period].reset_index(drop=True)
            size = len(keys)
            hours = keys.epoch_start_hours.to_numpy()[:,None] + 12*np.arange(60)
            station = np.repeat(keys.station,60)
            obs = observations.reindex(pd.MultiIndex.from_arrays([station, hours.ravel()])).to_numpy().reshape(size,60)
            issue = hours.ravel() - 12
            gusts = []
            eligible = np.isfinite(obs).all(axis=1)
            for lead in range(18,73,6):
                index = pd.MultiIndex.from_arrays([station,issue,issue+lead])
                data = records.reindex(index)
                ok = (data.index_h.to_numpy() <= hours.ravel()) & np.isfinite(data.gust.to_numpy())
                eligible &= ok.reshape(size,60).all(axis=1)
                gusts.append(data.gust.to_numpy().reshape(size,60))
            wind = np.stack(gusts,axis=2).reshape(size,60,5,2).max(axis=3)
            assert eligible.sum() == {'CAL':393, 'TEST':309, 'LATER':476}[period]
            yield period, keys[eligible].reset_index(drop=True), wind[eligible], obs[eligible]


def forecast_allows(outlook, offsets, length, fresh, start_limit, continuation):
    """Evaluate nominal shifts. An unsuccessful start is screened as a start again."""
    pos = offsets[:,None] + np.arange(3)
    covered = np.arange(3) < length[:,None]
    threshold = np.where((np.arange(3)==0) & fresh[:,None], start_limit, continuation)
    selected = np.take_along_axis(outlook, np.minimum(pos,4), axis=1)
    return np.all(~covered | ((pos < 5) & (selected <= threshold)),axis=1)


def schedule(x, y, later, start_limit, book_cont, update_cont=None):
    """No update_cont means honor. Infinity means no veto after progress."""
    n = len(x)
    left = np.broadcast_to(DURATION, (n,len(DURATION))).copy()
    finish = np.full_like(left,60)
    due = np.zeros(n, int)
    booked = np.full(n,-1,int)
    tried = np.zeros(n,bool)
    fails = np.zeros(n,int)
    changes = np.zeros((n,3),int)
    used = np.zeros(n,int)
    for k in range(60):
        wind = x[:,k]
        if update_cont is not None:
            rows = np.flatnonzero((booked>=0) & SENSITIVE[booked])
            job = booked[rows]
            length = left[rows,job]
            fresh = length == DURATION[job]
            ok = forecast_allows(wind[rows], np.maximum(0,due[rows]-k), length, fresh, start_limit, update_cont)
            dropped = rows[~ok]
            kind = np.where(~tried[dropped],0,np.where(fresh[~ok],1,2))
            changes[dropped,kind] += 1
            booked[dropped] = -1
            tried[dropped] = False
        # Minimize (delay, deadline) across ready tasks. Deadlines increase with task number.
        delay = np.full(n,5)
        free = booked < 0
        for job, parents in enumerate(PARENTS):
            available = free & (left[:,job]>0) & (delay>0)
            for parent in parents:
                available &= left[:,parent]==0
            rows = np.flatnonzero(available)
            if not rows.size:
                continue
            length = left[rows,job]
            fresh = length == DURATION[job]
            if SENSITIVE[job]:
                # Evaluate the five possible offsets together.
                allowed = np.ones((len(rows),5),bool)
                for pos in range(DURATION[job]):
                    required = length>pos
                    limit = np.where(fresh & (pos==0),start_limit,book_cont)
                    allowed[:, :5-pos] &= ~required[:,None] | (wind[rows,pos:] <= limit[:,None])
                    if pos:
                        allowed[:,5-pos:] &= ~required[:,None]
                offsets = np.where(allowed.any(axis=1),allowed.argmax(axis=1),5)
            else:
                offsets = np.zeros(len(rows),int)
            take = offsets < delay[rows]
            choice = rows[take]
            delay[choice] = offsets[take]
            booked[choice] = job
            due[choice] = k+offsets[take]
        rows = np.flatnonzero((booked>=0) & (due<=k))
        jobs = booked[rows]
        used[rows] += 1
        tried[rows] = True
        observed_limit = np.where(left[rows,jobs] == DURATION[jobs],12,later)
        bad = SENSITIVE[jobs] & (y[rows,k] > observed_limit)
        fails[rows[bad]] += 1
        left[rows[~bad],jobs[~bad]] -= 1
        done = left[rows,jobs] == 0
        finish[rows[done],jobs[done]] = k+1
        booked[rows[done]] = -1
        tried[rows[done]] = False
    remaining = left.sum(axis=1)
    assert np.array_equal(used+remaining,20+fails)
    # If work remains after shift 60, finish it in deadline order without
    # weather delays or further changes. Deadlines increase along every edge.
    # All tasks are overdue by this point. Hire is fixed for the first 60 shifts.
    extra_late = ((left>0)*np.cumsum(left,axis=1)).sum(axis=1)
    return pd.DataFrame(dict(fail=fails, idle=60-used, late=np.maximum(0,finish-DEADLINE).sum(axis=1),
                             extra_late=extra_late,
                             final=np.maximum(0,finish[:,-1]-30), change=changes.sum(axis=1),
                             withdraw=changes[:,0], pre=changes[:,1], post=changes[:,2], left=remaining))


def cost(record, rate=None, complete=False):
    if rate is None:
        delay = 30*(record.late + (record.extra_late if complete else 0))
    else:
        delay = rate*(record.final + (record.left if complete else 0))
    return (delay + 125*record.fail + 2*record.idle + 50*record.change)/100


def stats(keys, shared, diff):
    block = keys.epoch_start_hours//720
    totals = diff.groupby(block).agg(['sum','size'])
    groups = len(totals)
    draws = np.random.default_rng(20536).multinomial(groups,np.ones(groups)/groups,20000)
    values = (draws @ totals['sum'].to_numpy())/(draws @ totals['size'].to_numpy())
    lo,hi = np.quantile(values,[.025,.975])
    cohorts = diff[shared].groupby(keys.epoch_start_hours[shared]).mean()
    assert len(cohorts)==groups and shared.sum()==32*groups
    width = t.ppf(.975,groups-1)*cohorts.sem()
    return dict(mean=diff.mean(),lo=lo,hi=hi,disjoint=cohorts.mean(),
                t_lo=cohorts.mean()-width,t_hi=cohorts.mean()+width)


def run(root,analysis):
    directory = analysis/'review_closure'
    roster = pd.read_csv(analysis/'uncertainty/package_dates.csv')
    disjoint = roster.loc[roster.synchronized_disjoint & (roster.split!='CAL')]
    common = set.intersection(*(set(v.station) for _,v in disjoint.groupby(['split','epoch_start_hours'])))
    assert len(common)==32
    phase = pd.read_csv(directory/'phase_aligned_results.csv')
    contracts = pd.read_csv(directory/'contract_delay_pricing.csv')
    deletions = pd.read_csv(directory/'leave_one_group_out.csv')
    stages = pd.read_csv(directory/'stage_packages.csv')
    results = []
    settlement = []
    choices = {}
    counts = dict(phase_pairs=0,contract_pairs=0,deleted_groups=0,baseline_paths=0)
    for period,keys,x,y in inputs(root,roster):
        shared = keys.station.isin(common) & keys.synchronized_disjoint
        cache = {}
        def get(later,start,book,update=None):
            key = (later,start,book,update)
            if key not in cache:
                cache[key] = schedule(x,y,*key)
            return cache[key]

        if period == 'CAL':
            # Select against all eligible choices, including the no-forecast plan.
            selections = []
            for revise in (False,True):
                for later in (12,20):
                    options = [(np.inf,np.inf)] + [(s,c) for s in GRID for c in
                               ([s] if later==12 else [np.inf]+[v for v in GRID if v>=s])]
                    means = {}
                    for s,c in options:
                        policy = get(later,s,c,c if revise else None)
                        for rate in ([None,30,100,240] if later==12 else [None]):
                            for complete in (False,True):
                                score = cost(policy,rate,complete).mean()
                                means.setdefault((rate,complete),[]).append(score)
                    for (rate,complete),scores in means.items():
                        index = int(np.argmin(scores))
                        s,c = options[index]
                        chosen_plan = get(later,s,c,c if revise else None)
                        selections.append(dict(revise=revise,continuation=later,price=rate or 'task',
                                               start=s,later=c,cost=scores[index],candidate_count=len(options),
                                               complete=complete,unfinished=int((chosen_plan.left>0).sum()),
                                               remaining=int(chosen_plan.left.sum())))
                        choices[(later,rate,revise,complete)] = (s,c)
            chosen = [row['start'] for row in selections if not row['complete']]
            assert chosen == [15,11,13,15,12,15,12,13,15,13],chosen
            assert choices[(20,None,False,False)][1] == choices[(20,None,True,False)][1] == np.inf
            pd.DataFrame(selections).to_csv(directory/'verified_choices.csv',index=False,float_format='%.12g',lineterminator='\n')
            continue

        h,r = get(12,15,15),get(12,15,15,15)
        for code,frame in [('honor',h),('revise',r)]:
            existing = stages[(stages.policy==code) & (stages.period==period)]
            check = keys.merge(existing,on=['station','epoch_start_hours'],validate='1:1',how='left')
            np.testing.assert_allclose(cost(frame),check.cost,rtol=0,atol=1e-9)
            np.testing.assert_array_equal(frame.change,check.cancel)
            np.testing.assert_array_equal(frame.late,check.tardy_blocks)
            np.testing.assert_array_equal(frame.fail,check.exposed_blocks)
            counts['baseline_paths'] += len(frame)
        for row in contracts[contracts.period==period].itertuples():
            rate = None if row.tariff.startswith('task') else round(100*float(row.tariff.split('_')[1]))
            a,b = row.revise_cutoff,row.honor_cutoff
            rev,keep = get(12,a,a,a),get(12,b,b)
            delta = cost(rev,rate)-cost(keep,rate)
            calc = stats(keys,shared,delta)
            np.testing.assert_allclose(list(calc.values()),[row.mean_diff,row.ci_lo,row.ci_hi,row.disjoint_mean,
                                       row.disjoint_lo,row.disjoint_hi],atol=1e-9,rtol=0)
            assert (rev.final-keep.final).sum()==row.makespan_late_delta
            np.testing.assert_allclose(.5-delta.sum()/rev.change.sum(),row.break_even,atol=1e-9,rtol=0)
            counts['contract_pairs'] += 1
        for row in deletions[deletions.period==period].itertuples():
            group = keys.epoch_start_hours//720==row.group_id
            delta = cost(r)-cost(h)
            assert group.sum()==row.group_n
            np.testing.assert_allclose([delta[group].sum(),delta[~group].mean(),.5-delta[~group].sum()/r.change[~group].sum()],
                                       [row.group_rh_sum,row.loo_rh_mean,row.loo_rh_breakeven],atol=1e-9,rtol=0)
            counts['deleted_groups'] += 1

        for later,rate in [(12,None),(12,30),(12,100),(12,240),(20,None)]:
            for tune_tail,score_tail in [(False,False),(False,True),(True,True)]:
                bs,bc = choices[(later,rate,False,tune_tail)]
                rs,rc = choices[(later,rate,True,tune_tail)]
                selected_b = get(later,bs,bc)
                selected_r = get(later,rs,rc,rc)
                delta = cost(selected_r,rate,score_tail)-cost(selected_b,rate,score_tail)
                settlement.append(dict(period=period,observed_later=later,price=rate or 'task',
                                       tune_tail=tune_tail,score_tail=score_tail,
                                       honor_start=bs,honor_cont=bc,revise_start=rs,revise_cont=rc,
                                       honor_unfinished=(selected_b.left>0).sum(),
                                       revise_unfinished=(selected_r.left>0).sum(),
                                       honor_left=selected_b.left.sum(),revise_left=selected_r.left.sum(),
                                       **stats(keys,shared,delta)))
        keep = get(20,15,15)
        all15 = get(20,15,15,15)
        update20 = get(20,15,15,20)
        both20 = get(20,15,20,20)
        keep20 = get(20,15,20)
        start15 = get(20,15,np.inf,np.inf)
        for tag,rev,ref in [
            ('unadjusted_15_15',all15,keep),
            ('matched_15_20',both20,keep20),
            ('startonly_15_inf',start15,get(20,15,np.inf)),
            ('cal_tuned_13_vs_12_inf',get(20,13,np.inf,np.inf),get(20,12,np.inf))]:
            old = phase.loc[(phase.period==period) & (phase.comparison=='revise_vs_honor_'+tag)].iloc[0]
            calc = stats(keys,shared,cost(rev)-cost(ref))
            np.testing.assert_allclose(list(calc.values()),old[['mean_diff','ci_lo','ci_hi','disjoint_mean','disjoint_lo','disjoint_hi']].to_numpy(float),atol=1e-9,rtol=0)
            assert rev.change.sum()==old.change_delta and rev.post.sum()==old.breaks_post_prog
            counts['phase_pairs'] += 1
        # Sequential differences telescope at package level. The first step varies
        # the update screen only. All replacement bookings obey the original rule.
        pairs = [('all15_minus_honor',all15,keep,None),
                 ('only_update20_minus_honor',update20,keep,None),
                 ('only_update20_minus_all15',update20,all15,None),
                 ('both20_minus_only_update20',both20,update20,None),
                 ('both20_minus_all15',both20,all15,None),
                 ('honor20_minus_honor15',keep20,keep,None),
                 ('matched_12_start',get(20,12,np.inf,np.inf),get(20,12,np.inf),None)]
        for name,a,b,rate in pairs:
            change = cost(a,rate)-cost(b,rate)
            totals = (a-b).sum()
            assert a.left.sum()+b.left.sum()==0
            results.append(dict(period=period,contrast=name,n=len(keys),mean_left=cost(a,rate).mean(),
                                mean_right=cost(b,rate).mean(),**stats(keys,shared,change),
                                failures=totals.fail,late=totals.late,final=totals.final,changes=totals.change,
                                post=totals.post,pre_fee=change.sum()-.5*totals.change,
                                left_a=a.left.sum(),left_b=b.left.sum()))
    pd.DataFrame(results).to_csv(directory/'update_only.csv',index=False,float_format='%.12g',lineterminator='\n')
    pd.DataFrame(settlement).to_csv(directory/'tail_pricing.csv',index=False,float_format='%.12g',lineterminator='\n')
    print('Independent paired checks:',counts)
    print(pd.DataFrame(results).round(4).to_string(index=False))


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))

