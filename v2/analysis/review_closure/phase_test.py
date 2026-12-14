"""Compare disruption labels at first progress and in subsequent shifts, on paired schedules.

Run from the analysis root rebuilt by run_reproduction.py. The input reader
supplies eligible issues. Dispatch and all monetary accounting below are scalar
and independent of the vector scheduling functions.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import t as student
from advance_booking import load_packages

LENGTH = (2, 2, 3, 2, 2, 2, 2, 2, 1, 2)
PARENTS = ((), (0,), (1,), (2,), (2,), (3,), (4,), (5, 6), (7,), (8,))
DUE = (3, 6, 10, 14, 16, 20, 22, 26, 27, 30)
INSENSITIVE = {0, 1, 8}
METRICS = ['idle_blocks', 'tardy_blocks', 'exposed_blocks', 'withdraw_before_work',
           'interrupt_after_work', 'remaining_blocks', 'cost']


def schedule(forecast, measured, policy, first, later, cutoff=15):
    """One crane, no sharing within a shift. A failure leaves progress unchanged."""
    left = list(LENGTH)
    end = [60] * len(left)
    reserved = None
    start = None
    attempted = False
    failed = busy = withdrawals = breaks = 0
    for shift, outlook in enumerate(forecast):
        def fits(task, offset):
            if task in INSENSITIVE or policy == 'blind':
                return True
            span = 1 if policy == 'current' else left[task]
            return offset + span <= len(outlook) and max(outlook[offset:offset+span]) <= cutoff

        if reserved is not None and policy == 'revise' and not fits(reserved, max(start-shift, 0)):
            withdrawals += int(not attempted)
            breaks += int(attempted)
            reserved = None
        if reserved is None:
            ready = [j for j, duration in enumerate(left) if duration and not any(left[g] for g in PARENTS[j])]
            # Deadlines are strictly increasing on the single-crane network.
            offsets = range(5) if policy in ('honor', 'revise') else range(1)
            slot = next(((off, j) for off in offsets for j in ready if fits(j, off)), None)
            if slot is None:
                continue
            delay, reserved = slot
            start = shift + delay
            attempted = False
        if start > shift:
            continue
        busy += 1
        attempted = True
        j = reserved
        limit = first if left[j] == LENGTH[j] else later
        if j not in INSENSITIVE and measured[shift] > limit:
            failed += 1
            continue
        left[j] -= 1
        if not left[j]:
            end[j] = shift + 1
            reserved = None
    assert busy == 20 - sum(left) + failed
    late = sum(max(0, finish - due) for finish, due in zip(end, DUE))
    idle = 60 - busy
    cents = 2*idle + 30*late + 125*failed + 50*(withdrawals+breaks)
    return [idle, late, failed, withdrawals, breaks, sum(left), cents / 100]


def interval(delta, starts, disjoint):
    if disjoint:
        cohorts = delta.groupby(starts).mean()
        half = student.ppf(.975, len(cohorts)-1) * cohorts.sem()
        return len(cohorts), cohorts.mean()-half, cohorts.mean()+half
    groups = delta.groupby(starts//720).agg(['sum','size'])
    count = len(groups)
    weights = np.random.default_rng(20536).multinomial(count, np.full(count,1/count),size=20000)
    draws = (weights @ groups['sum'].to_numpy()) / (weights @ groups['size'].to_numpy())
    return count, *np.quantile(draws,[.025,.975])


def run(root, analysis):
    directory = analysis/'review_closure'
    dates = analysis/'uncertainty/package_dates.csv'
    cohorts = pd.read_csv(dates).query('synchronized_disjoint and split != "CAL"')
    common = set.intersection(*(set(g.station) for _,g in cohorts.groupby(['split','epoch_start_hours'])))
    assert len(common) == 32
    reference = pd.read_csv(directory/'stage_packages.csv')
    rows = []
    fits = []
    for period, keys, curves, event, _ in load_packages(root/'outputs',root/'archive',dates):
        source = 'epochs_holdout.csv' if period=='LATER' else 'epochs_multi3.csv'
        weather = pd.read_csv(root/'outputs'/source, usecols=['epoch','station_id','obs_max_gust_L12'])
        weather['hour'] = pd.to_datetime(weather.epoch,utc=True).to_numpy(dtype='datetime64[h]').astype('int64')
        weather = weather.set_index(['station_id','hour'])
        times = keys.epoch_start_hours.to_numpy()[:,None] + 12*np.arange(60)
        index = pd.MultiIndex.from_arrays([np.repeat(keys.station,60),times.ravel()])
        measured = weather.loc[index,'obs_max_gust_L12'].to_numpy().reshape(-1,60)
        assert np.isfinite(measured).all() and np.array_equal(event,measured>12)
        if period=='CAL':
            continue
        shared = keys.synchronized_disjoint & keys.station.isin(common)
        assert keys[shared].groupby('epoch_start_hours').size().eq(32).all()
        inputs = list(zip(curves.tolist(),measured.tolist()))
        for first, later in [(12,12),(12,20),(20,20)]:
            values = {}
            for policy, cutoff in [('blind',15),('current',15),('wait',15),('honor',15),('revise',15),('current',12),('current',18)]:
                label = policy if cutoff==15 else 'screen'+str(cutoff)
                data = pd.DataFrame([schedule(x,y,policy,first,later,cutoff) for x,y in inputs],columns=METRICS)
                values[label] = data
                if later==12 and cutoff==15:
                    actual = reference[(reference.period==period)&(reference.policy==policy)]
                    expected = keys.merge(actual,on=['station','epoch_start_hours'],validate='one_to_one',how='left')
                    np.testing.assert_allclose(data.to_numpy(),expected[METRICS].to_numpy(),rtol=0,atol=1e-9)
                    fits.append((period,policy,len(data),len(METRICS)))
            for left,right in [('screen12','blind'),('screen18','blind'),('current','blind'),('wait','current'),
                               ('honor','wait'),('honor','blind'),('revise','honor'),('revise','blind')]:
                diff = values[left]-values[right]
                for subset, ix in [('full',keys.index),('disjoint',keys.index[shared])]:
                    z = diff.loc[ix]
                    groups,lo,hi = interval(z.cost,keys.loc[ix,'epoch_start_hours'],subset=='disjoint')
                    changes = z.withdraw_before_work.sum()+z.interrupt_after_work.sum()
                    rows.append(dict(period=period,first=first,subsequent=later,rule=left,reference=right,
                                     support=subset,n=len(ix),groups=groups,mean=z.cost.mean(),lo=lo,hi=hi,
                                     failure_delta=z.exposed_blocks.sum(),late_delta=z.tardy_blocks.sum(),
                                     change_delta=changes,fee_free=z.cost.sum()-.5*changes,
                                     remaining_left=values[left].loc[ix,'remaining_blocks'].sum(),
                                     remaining_right=values[right].loc[ix,'remaining_blocks'].sum()))
    assert sum(item[2] for item in fits)==3925
    pd.DataFrame(rows).to_csv(directory/'phase_results.csv', index=False, float_format='%.12g',lineterminator='\n')
    print('Scalar comparison against base trajectories', fits)


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))
