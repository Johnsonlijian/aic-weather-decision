"""Independent verification of phase-aligned two-limit rules, contract delay pricing, and leave-one-group-out stability.

This script extends the review-closure computations without importing or modifying
the existing production simulator outputs. It cross-checks all 3,925 base trajectories
against stage_packages.csv and all overlapping rows against phase_results.csv, then
evaluates:
  1. Two-limit (12/20 m/s) observed disruption rules under:
       - unadjusted single-cutoff forecast screen (15/15),
       - phase-matched forecast screen (15/20),
       - start-only forecast screen (15/inf, no continuation screening/interruption),
       - continuous-progress reset check (restarting after interruption resets to 12 m/s),
       - 2024 CAL-retuned phase-aware rules (honor vs revise),
       - start-screen 12 m/s with and without re-screening after a failed first attempt.
  2. Contract delay-pricing sensitivity:
       - milestone-summed task tardiness (0.30 L/task-shift),
       - final-package completion (makespan > 30) tardiness at 0.30, 1.00, and 2.40 L/shift,
       both repricing fixed 15 m/s schedules and retuning cutoffs on 2024 CAL.
  3. Leave-one-30-day-group-out sensitivity across all 7 TEST and 11 LATER start groups.
"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import t as student

sys.path.insert(0, str(Path(__file__).resolve().parent))
from advance_booking import load_packages

LENGTH = (2, 2, 3, 2, 2, 2, 2, 2, 1, 2)
PARENTS = ((), (0,), (1,), (2,), (2,), (3,), (4,), (5, 6), (7,), (8,))
DUE = (3, 6, 10, 14, 16, 20, 22, 26, 27, 30)
INSENSITIVE = {0, 1, 8}
GUST = (7, 9, 11, 12, 13, 15, 18, 21)
COLS = [
    'cost', 'fee_free', 'failed', 'late_tasks', 'makespan_late', 'idle',
    'changes', 'withdrawals', 'breaks_pre', 'breaks_post', 'remaining',
    'cost_ms03', 'cost_ms10', 'cost_ms24',
]


def schedule_phase(
    forecast, measured, policy, first_obs=12, later_obs=12,
    c_start=15, c_cont=15, phase_aware=False,
    rescreen_after_failed_start=False, reset_on_interrupt=False,
):
    """Independent scalar dispatcher supporting phase-matched cutoffs and makespan accounting."""
    left = list(LENGTH)
    end = [60] * len(left)
    reserved = None
    start = None
    attempted = False
    active_prog = False
    failed = busy = withdrawals = breaks_pre = breaks_post = 0

    for shift, outlook in enumerate(forecast):
        def has_prog(task):
            return active_prog if reset_on_interrupt else (left[task] < LENGTH[task])

        def req_cut(task, m):
            if not phase_aware:
                return c_start
            if has_prog(task) or (m > 0):
                return c_cont
            return c_start

        def fits(task, offset):
            if task in INSENSITIVE or policy == 'blind':
                return True
            span = 1 if policy == 'current' else left[task]
            if offset + span > len(outlook):
                return False
            for m in range(span):
                cut = req_cut(task, m)
                if cut is not None and outlook[offset + m] > cut:
                    return False
            return True

        if (
            rescreen_after_failed_start
            and policy == 'current'
            and reserved is not None
            and reserved not in INSENSITIVE
            and left[reserved] == LENGTH[reserved]
        ):
            reserved = None
            attempted = False
            active_prog = False

        if reserved is not None and policy == 'revise' and not fits(reserved, max(start - shift, 0)):
            prog = left[reserved] < LENGTH[reserved]
            if not attempted:
                withdrawals += 1
            elif not prog:
                breaks_pre += 1
            else:
                breaks_post += 1
            reserved = None
            attempted = False
            active_prog = False

        if reserved is None:
            ready = [j for j, dur in enumerate(left) if dur and not any(left[g] for g in PARENTS[j])]
            offsets = range(5) if policy in ('honor', 'revise') else range(1)
            slot = next(((off, j) for off in offsets for j in ready if fits(j, off)), None)
            if slot is None:
                continue
            delay, reserved = slot
            start = shift + delay
            attempted = False
            active_prog = False

        if start > shift:
            continue
        busy += 1
        attempted = True
        j = reserved
        is_cont = active_prog if reset_on_interrupt else (left[j] < LENGTH[j])
        limit = later_obs if is_cont else first_obs
        if j not in INSENSITIVE and measured[shift] > limit:
            failed += 1
            continue
        left[j] -= 1
        active_prog = True
        if not left[j]:
            end[j] = shift + 1
            reserved = None
            attempted = False
            active_prog = False

    assert busy == 20 - sum(left) + failed
    late_tasks = sum(max(0, fin - d) for fin, d in zip(end, DUE))
    makespan_late = max(0, max(end) - 30)
    idle = 60 - busy
    changes = withdrawals + breaks_pre + breaks_post
    fee_free_cents = 2 * idle + 30 * late_tasks + 125 * failed
    cost_cents = fee_free_cents + 50 * changes
    cost_ms03 = (2 * idle + 30 * makespan_late + 125 * failed + 50 * changes) / 100.0
    cost_ms10 = (2 * idle + 100 * makespan_late + 125 * failed + 50 * changes) / 100.0
    cost_ms24 = (2 * idle + 240 * makespan_late + 125 * failed + 50 * changes) / 100.0
    return (
        cost_cents / 100.0, fee_free_cents / 100.0, failed, late_tasks, makespan_late,
        idle, changes, withdrawals, breaks_pre, breaks_post, sum(left),
        cost_ms03, cost_ms10, cost_ms24,
    )


def ci_30d(delta, starts, seed=20536):
    g = pd.Series(delta).groupby(starts // 720).agg(['sum', 'size'])
    cnt = len(g)
    weights = np.random.default_rng(seed).multinomial(cnt, np.full(cnt, 1 / cnt), size=20000)
    draws = (weights @ g['sum'].to_numpy()) / (weights @ g['size'].to_numpy())
    lo, hi = np.quantile(draws, [0.025, 0.975])
    return cnt, float(lo), float(hi)


def ci_disjoint(delta, starts, mask):
    s = pd.Series(delta)[mask]
    cohorts = s.groupby(starts[mask]).mean()
    half = student.ppf(0.975, len(cohorts) - 1) * cohorts.sem()
    return len(cohorts), float(cohorts.mean()), float(cohorts.mean() - half), float(cohorts.mean() + half)


def ci_breakeven(fee_free_diff, changes, starts, seed=20536):
    g = pd.DataFrame({'ff': fee_free_diff, 'ch': changes, 'grp': starts // 720}).groupby('grp').sum()
    cnt = len(g)
    weights = np.random.default_rng(seed).multinomial(cnt, np.full(cnt, 1 / cnt), size=20000)
    num = -(weights @ g['ff'].to_numpy())
    den = weights @ g['ch'].to_numpy()
    valid = den > 0
    if not valid.all():
        return np.nan, np.nan
    ratios = num / den
    lo, hi = np.quantile(ratios, [0.025, 0.975])
    return float(lo), float(hi)


def run(root: Path, analysis: Path):
    rc = analysis / 'review_closure'
    dates_path = analysis / 'uncertainty' / 'package_dates.csv'
    cohorts_df = pd.read_csv(dates_path).query('synchronized_disjoint and split != "CAL"')
    common = set.intersection(*(set(g.station) for _, g in cohorts_df.groupby(['split', 'epoch_start_hours'])))
    assert len(common) == 32

    loaded = {}
    for period, keys, curves, event, _ in load_packages(root / 'outputs', root / 'archive', dates_path):
        source = 'epochs_holdout.csv' if period == 'LATER' else 'epochs_multi3.csv'
        weather = pd.read_csv(root / 'outputs' / source, usecols=['epoch', 'station_id', 'obs_max_gust_L12'])
        weather['hour'] = pd.to_datetime(weather.epoch, utc=True).to_numpy(dtype='datetime64[h]').astype('int64')
        weather = weather.set_index(['station_id', 'hour'])
        times = keys.epoch_start_hours.to_numpy()[:, None] + 12 * np.arange(60)
        index = pd.MultiIndex.from_arrays([np.repeat(keys.station, 60), times.ravel()])
        measured = weather.loc[index, 'obs_max_gust_L12'].to_numpy().reshape(-1, 60)
        assert np.isfinite(measured).all() and np.array_equal(event, measured > 12)
        shared = (keys.synchronized_disjoint & keys.station.isin(common)).to_numpy()
        loaded[period] = (keys, curves.tolist(), measured.tolist(), shared)

    def eval_pol(period, **kw):
        _, curves, measured, _ = loaded[period]
        return pd.DataFrame([schedule_phase(x, y, **kw) for x, y in zip(curves, measured)], columns=COLS)

    # Verify exact match on all 3,925 base trajectories against stage_packages.csv
    ref_stage = pd.read_csv(rc / 'stage_packages.csv')
    checked_trajectories = 0
    for period in ('TEST', 'LATER'):
        keys = loaded[period][0]
        for pol in ('blind', 'current', 'wait', 'honor', 'revise'):
            df = eval_pol(period, policy=pol, first_obs=12, later_obs=12, c_start=15, c_cont=15)
            act = ref_stage[(ref_stage.period == period) & (ref_stage.policy == pol)]
            exp = keys.merge(act, on=['station', 'epoch_start_hours'], validate='one_to_one', how='left')
            np.testing.assert_allclose(df['cost'].to_numpy(), exp['cost'].to_numpy(), rtol=0, atol=1e-9)
            np.testing.assert_allclose(df['failed'].to_numpy(), exp['exposed_blocks'].to_numpy(), rtol=0, atol=1e-9)
            np.testing.assert_allclose(df['late_tasks'].to_numpy(), exp['tardy_blocks'].to_numpy(), rtol=0, atol=1e-9)
            checked_trajectories += len(df)
    assert checked_trajectories == 3925

    # 1. CAL tuning under 12/20 observed thresholds
    cal_12_20 = {}
    for pol in ('current', 'wait', 'honor', 'revise'):
        best_single = min(
            [None] + list(GUST),
            key=lambda cs: eval_pol('CAL', policy=('blind' if cs is None else pol),
                                    first_obs=12, later_obs=20, c_start=(cs or 99), c_cont=(cs or 99), phase_aware=False).cost.mean()
        )
        best_pair = None
        for cs in [None] + list(GUST):
            cc_opts = [None] if cs is None else [None] + [g for g in GUST if g >= cs]
            for cc in cc_opts:
                m = eval_pol('CAL', policy=('blind' if cs is None else pol),
                             first_obs=12, later_obs=20, c_start=cs, c_cont=cc, phase_aware=True).cost.mean()
                if best_pair is None or m < best_pair[0]:
                    best_pair = (float(m), cs, cc)
        cal_12_20[pol] = dict(best_single=best_single, best_pair_mean=best_pair[0],
                              best_c_start=best_pair[1], best_c_cont=best_pair[2])
    assert cal_12_20['honor']['best_c_start'] == 12 and cal_12_20['honor']['best_c_cont'] is None
    assert cal_12_20['revise']['best_c_start'] == 13 and cal_12_20['revise']['best_c_cont'] is None

    # 2. Full phase-aligned two-limit comparison matrix
    phase_rows = []
    specs = [
        # (obs_label, first_obs, later_obs, rule_label, left_kw, right_kw)
        ('12/12', 12, 12, 'screen12_vs_blind',
         dict(policy='current', c_start=12, c_cont=12, phase_aware=False),
         dict(policy='blind', c_start=15, c_cont=15, phase_aware=False)),
        ('12/12', 12, 12, 'revise_vs_honor_15_15',
         dict(policy='revise', c_start=15, c_cont=15, phase_aware=False),
         dict(policy='honor', c_start=15, c_cont=15, phase_aware=False)),
        ('12/20', 12, 20, 'screen12_vs_blind',
         dict(policy='current', c_start=12, c_cont=12, phase_aware=False),
         dict(policy='blind', c_start=15, c_cont=15, phase_aware=False)),
        ('12/20', 12, 20, 'screen12_rescreen_vs_blind',
         dict(policy='current', c_start=12, c_cont=12, phase_aware=False, rescreen_after_failed_start=True),
         dict(policy='blind', c_start=15, c_cont=15, phase_aware=False)),
        ('12/20', 12, 20, 'revise_vs_honor_unadjusted_15_15',
         dict(policy='revise', c_start=15, c_cont=15, phase_aware=False),
         dict(policy='honor', c_start=15, c_cont=15, phase_aware=False)),
        ('12/20', 12, 20, 'revise_vs_honor_matched_15_20',
         dict(policy='revise', c_start=15, c_cont=20, phase_aware=True),
         dict(policy='honor', c_start=15, c_cont=20, phase_aware=True)),
        ('12/20', 12, 20, 'revise_vs_honor_matched_15_20_reset',
         dict(policy='revise', c_start=15, c_cont=20, phase_aware=True, reset_on_interrupt=True),
         dict(policy='honor', c_start=15, c_cont=20, phase_aware=True, reset_on_interrupt=True)),
        ('12/20', 12, 20, 'revise_vs_honor_startonly_15_inf',
         dict(policy='revise', c_start=15, c_cont=None, phase_aware=True),
         dict(policy='honor', c_start=15, c_cont=None, phase_aware=True)),
        ('12/20', 12, 20, 'revise_vs_honor_cal_tuned_13_vs_12_inf',
         dict(policy='revise', c_start=13, c_cont=None, phase_aware=True),
         dict(policy='honor', c_start=12, c_cont=None, phase_aware=True)),
        ('12/20', 12, 20, 'honor_cal_12_inf_vs_blind',
         dict(policy='honor', c_start=12, c_cont=None, phase_aware=True),
         dict(policy='blind', c_start=15, c_cont=15, phase_aware=False)),
        ('20/20', 20, 20, 'screen12_vs_blind',
         dict(policy='current', c_start=12, c_cont=12, phase_aware=False),
         dict(policy='blind', c_start=15, c_cont=15, phase_aware=False)),
        ('20/20', 20, 20, 'screen18_vs_blind',
         dict(policy='current', c_start=18, c_cont=18, phase_aware=False),
         dict(policy='blind', c_start=15, c_cont=15, phase_aware=False)),
        ('20/20', 20, 20, 'revise_vs_honor_15_15',
         dict(policy='revise', c_start=15, c_cont=15, phase_aware=False),
         dict(policy='honor', c_start=15, c_cont=15, phase_aware=False)),
    ]

    for period in ('TEST', 'LATER'):
        keys, _, _, shared = loaded[period]
        starts = keys.epoch_start_hours.to_numpy()
        for obs_label, f_obs, l_obs, comp, lkw, rkw in specs:
            a = eval_pol(period, first_obs=f_obs, later_obs=l_obs, **lkw)
            b = eval_pol(period, first_obs=f_obs, later_obs=l_obs, **rkw)
            d = (a.cost - b.cost).to_numpy()
            ff = (a.fee_free - b.fee_free).to_numpy()
            ch = (a.changes - b.changes).to_numpy()
            grp_cnt, lo, hi = ci_30d(d, starts)
            d_cnt, d_mean, d_lo, d_hi = ci_disjoint(d, starts, shared)
            be = float(-ff.sum() / ch.sum()) if ch.sum() > 0 else np.nan
            be_lo, be_hi = ci_breakeven(ff, ch, starts) if ch.sum() > 0 else (np.nan, np.nan)
            phase_rows.append(dict(
                period=period, observed=obs_label, comparison=comp, n=len(d), groups=grp_cnt,
                mean_left=float(a.cost.mean()), mean_right=float(b.cost.mean()),
                mean_diff=float(d.mean()), ci_lo=lo, ci_hi=hi,
                disjoint_n=int(shared.sum()), disjoint_groups=d_cnt,
                disjoint_mean=d_mean, disjoint_lo=d_lo, disjoint_hi=d_hi,
                failure_delta=int((a.failed - b.failed).sum()),
                late_delta=int((a.late_tasks - b.late_tasks).sum()),
                change_delta=int(ch.sum()),
                withdrawals=int(a.withdrawals.sum()),
                breaks_pre_prog=int(a.breaks_pre.sum()),
                breaks_post_prog=int(a.breaks_post.sum()),
                pre_fee_sum=float(ff.sum()),
                break_even=be, be_lo=be_lo, be_hi=be_hi,
                rem_left=int(a.remaining.sum()), rem_right=int(b.remaining.sum()),
            ))

    phase_df = pd.DataFrame(phase_rows)
    # Cross-check exact consistency with phase_results.csv on overlapping rows
    old_phase = pd.read_csv(rc / 'phase_results.csv')
    for (p, obs, comp, f, s, r_old, ref_old) in [
        ('TEST', '12/12', 'screen12_vs_blind', 12, 12, 'screen12', 'blind'),
        ('LATER', '12/12', 'screen12_vs_blind', 12, 12, 'screen12', 'blind'),
        ('TEST', '12/20', 'screen12_vs_blind', 12, 20, 'screen12', 'blind'),
        ('LATER', '12/20', 'screen12_vs_blind', 12, 20, 'screen12', 'blind'),
        ('TEST', '12/20', 'revise_vs_honor_unadjusted_15_15', 12, 20, 'revise', 'honor'),
        ('LATER', '12/20', 'revise_vs_honor_unadjusted_15_15', 12, 20, 'revise', 'honor'),
        ('TEST', '20/20', 'screen12_vs_blind', 20, 20, 'screen12', 'blind'),
        ('LATER', '20/20', 'screen12_vs_blind', 20, 20, 'screen12', 'blind'),
    ]:
        row_new = phase_df[(phase_df.period == p) & (phase_df.observed == obs) & (phase_df.comparison == comp)].iloc[0]
        row_old = old_phase[(old_phase['period'] == p) & (old_phase['first'] == f) & (old_phase['subsequent'] == s)
                            & (old_phase['rule'] == r_old) & (old_phase['reference'] == ref_old) & (old_phase['support'] == 'full')].iloc[0]
        np.testing.assert_allclose(row_new.mean_diff, row_old['mean'], atol=1e-10)
        np.testing.assert_allclose(row_new.ci_lo, row_old.lo, atol=1e-10)
        np.testing.assert_allclose(row_new.ci_hi, row_old.hi, atol=1e-10)
    phase_df.to_csv(rc / 'phase_aligned_results.csv', index=False, float_format='%.12g', lineterminator='\n')

    # 3. Contract delay-pricing sensitivity (fixed 15 m/s repricing + CAL-retuned)
    contract_rows = []
    cal_ms_selected = {}
    for col, tariff_name in [
        ('cost', 'task_summed_0.30'),
        ('cost_ms03', 'makespan_0.30'),
        ('cost_ms10', 'makespan_1.00'),
        ('cost_ms24', 'makespan_2.40'),
    ]:
        sel = {}
        for pol in ('honor', 'revise'):
            best_g = min([None] + list(GUST),
                         key=lambda g: eval_pol('CAL', policy=('blind' if g is None else pol),
                                                c_start=(g or 99), c_cont=(g or 99))[col].mean())
            sel[pol] = best_g
        cal_ms_selected[tariff_name] = sel
        for mode, h_cut, r_cut in [('fixed_15ms', 15, 15), ('cal_retuned', sel['honor'], sel['revise'])]:
            if mode == 'cal_retuned' and h_cut == 15 and r_cut == 15 and tariff_name == 'task_summed_0.30':
                continue
            for period in ('TEST', 'LATER'):
                keys, _, _, shared = loaded[period]
                starts = keys.epoch_start_hours.to_numpy()
                h = eval_pol(period, policy=('blind' if h_cut is None else 'honor'), c_start=(h_cut or 99), c_cont=(h_cut or 99))
                r = eval_pol(period, policy=('blind' if r_cut is None else 'revise'), c_start=(r_cut or 99), c_cont=(r_cut or 99))
                d = (r[col] - h[col]).to_numpy()
                ff = ((r[col] - 0.5 * r.changes) - (h[col] - 0.5 * h.changes)).to_numpy()
                ch = r.changes.to_numpy()
                grp_cnt, lo, hi = ci_30d(d, starts)
                d_cnt, d_mean, d_lo, d_hi = ci_disjoint(d, starts, shared)
                be = float(-ff.sum() / ch.sum()) if ch.sum() > 0 else np.nan
                be_lo, be_hi = ci_breakeven(ff, ch, starts) if ch.sum() > 0 else (np.nan, np.nan)
                contract_rows.append(dict(
                    period=period, tariff=tariff_name, selection_mode=mode,
                    honor_cutoff=str(h_cut), revise_cutoff=str(r_cut),
                    n=len(d), mean_revise=float(r[col].mean()), mean_honor=float(h[col].mean()),
                    mean_diff=float(d.mean()), ci_lo=lo, ci_hi=hi,
                    disjoint_mean=d_mean, disjoint_lo=d_lo, disjoint_hi=d_hi,
                    failure_delta=int((r.failed - h.failed).sum()),
                    task_late_delta=int((r.late_tasks - h.late_tasks).sum()),
                    makespan_late_delta=int((r.makespan_late - h.makespan_late).sum()),
                    changes=int(ch.sum()), pre_fee_sum=float(ff.sum()),
                    break_even=be, be_lo=be_lo, be_hi=be_hi,
                ))
    contract_df = pd.DataFrame(contract_rows)
    contract_df.to_csv(rc / 'contract_delay_pricing.csv', index=False, float_format='%.12g', lineterminator='\n')

    # 4. Leave-one-30-day-group-out sensitivity (base 12/12, 15 m/s)
    loo_rows = []
    for period in ('TEST', 'LATER'):
        keys, _, _, _ = loaded[period]
        starts = keys.epoch_start_hours.to_numpy()
        gids = starts // 720
        b = eval_pol(period, policy='blind', c_start=15, c_cont=15)
        h = eval_pol(period, policy='honor', c_start=15, c_cont=15)
        r = eval_pol(period, policy='revise', c_start=15, c_cont=15)
        rh = (r.cost - h.cost).to_numpy()
        hb = (h.cost - b.cost).to_numpy()
        rb = (r.cost - b.cost).to_numpy()
        rh_ff = (r.fee_free - h.fee_free).to_numpy()
        ch = r.changes.to_numpy()
        dates_utc = pd.to_datetime(starts, unit='h', utc=True)
        for g in np.unique(gids):
            m = gids == g
            keep = ~m
            loo_rows.append(dict(
                period=period, group_id=int(g),
                start_min=dates_utc[m].min().strftime('%Y-%m-%d'),
                start_max=dates_utc[m].max().strftime('%Y-%m-%d'),
                group_n=int(m.sum()),
                group_rh_sum=float(rh[m].sum()),
                group_rh_mean=float(rh[m].mean()),
                group_fail_delta=int((r.failed - h.failed).to_numpy()[m].sum()),
                group_late_delta=int((r.late_tasks - h.late_tasks).to_numpy()[m].sum()),
                group_changes=int(ch[m].sum()),
                loo_rh_mean=float(rh[keep].mean()),
                loo_rh_breakeven=float(-rh_ff[keep].sum() / ch[keep].sum()),
                loo_hb_mean=float(hb[keep].mean()),
                loo_rb_mean=float(rb[keep].mean()),
            ))
    loo_df = pd.DataFrame(loo_rows)
    loo_df.to_csv(rc / 'leave_one_group_out.csv', index=False, float_format='%.12g', lineterminator='\n')

    summary = dict(
        checked_base_trajectories=checked_trajectories,
        cal_12_20_tuning=cal_12_20,
        cal_makespan_tuning=cal_ms_selected,
        phase_rows=len(phase_df),
        contract_rows=len(contract_df),
        loo_rows=len(loo_df),
        status='PASS',
    )
    (rc / 'phase_contract_summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=2))
    print('\nKey phase-aligned 12/20 rows:')
    print(phase_df[phase_df.observed == '12/20'][['period', 'comparison', 'mean_diff', 'ci_lo', 'ci_hi', 'pre_fee_sum', 'change_delta', 'break_even']].round(3).to_string(index=False))
    print('\nKey contract delay-pricing rows:')
    print(contract_df[['period', 'tariff', 'selection_mode', 'honor_cutoff', 'revise_cutoff', 'mean_diff', 'ci_lo', 'ci_hi', 'break_even']].round(3).to_string(index=False))


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]))
