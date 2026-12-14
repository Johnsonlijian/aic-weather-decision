"""Recover the historical seven-by-four table, then change one group of assumptions at a time.

For historical diagnosis only. New results use the shift-start and reservation
engines. Pass the extracted package root and rebuilt analysis directory.
"""
import json
import subprocess
import sys
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'package'))
import replay
import work_package as old
from work_package_intervals import SCENARIO_ORDER, CONTROLLER_ORDER


def recover(root, target):
    (target/'outputs').mkdir(exist_ok=True,parents=True)
    for script, seed in [('run_work_package.py',20260916),('work_package_intervals.py',20260922)]:
        args = [sys.executable,'-B',str(HERE/script),'--root',str(target),'--seed',str(seed),'--draws','2000']
        if script == 'run_work_package.py':
            args.extend(['--table',str((root/'outputs/epochs_multi3.csv').resolve())])
        subprocess.run(args, check=True)


def signals(frame, settled):
    fit = frame.loc[frame.split=='FIT']
    if settled:
        cutoff = frame.loc[frame.split=='CAL','epoch'].min()
        fit = fit.loc[fit.epoch + pd.Timedelta(hours=12) <= cutoff]
    data = frame.loc[frame.split=='TEST'].copy()
    def probability(group, x):
        return replay.BinnedCalibrator().fit(group.block_max_L12,group['L12_thr12.0']).predict(x)
    data['probability'] = probability(fit,data.block_max_L12)
    for lead,g in data.groupby('lead_L12'):
        data.loc[g.index,'lead_probability'] = probability(fit[fit.lead_L12==lead],g.block_max_L12)
    keys,stack = replay.assemble(data,'TEST')
    return keys, replay.actions(stack,{}), stack['y'].astype(bool)


def option(controller, value):
    if controller == 'no_weather':
        return 'off'
    if controller == 'operating_limit':
        return 'g12'
    if controller == 'tuned_threshold':
        return 'g'+str(int(value))
    return ('l' if controller=='calibrated_by_lead' else 'p') + str(value)


def compare(root, analysis, target):
    directory = analysis/'historical'
    output = target/'outputs'
    table = json.loads((output/'g5_work_package_table.json').read_text(encoding='utf8'))['table']
    runs = pd.read_csv(output/'g5_work_package_runs.csv')
    selected = pd.read_csv(analysis/'package/selected_runs.csv').query('split=="TEST"')
    tuning = pd.read_csv(analysis/'package/calibration_candidates.csv')
    frame = replay.read_epochs(root/'outputs/epochs_multi3.csv')
    keys, dated, event = signals(frame,False)
    revised_keys, purged, check = signals(frame,True)
    pd.testing.assert_frame_equal(keys,revised_keys)
    np.testing.assert_array_equal(event,check)
    index = ['station','epoch_start_hours']
    rows = []
    for scenario in SCENARIO_ORDER:
        tariff = replay.TARIFF[scenario]
        _, due = replay.dry_deadlines(tariff.cranes)
        for controller in CONTROLLER_ORDER:
            mask = (runs.scenario==scenario)&(runs.controller==controller)
            original = runs[mask].sort_values(index).reset_index(drop=True)
            revised = selected[(selected.scenario==scenario)&(selected.controller==controller)].sort_values(index).reset_index(drop=True)
            for group in (original, revised):
                np.testing.assert_array_equal(keys[index].values,group[index].values)
            assert len(original)==309 and original.tuned_param.nunique(dropna=False)==1
            trigger = option(controller,original.tuned_param.iloc[0])
            mode = {'calibrated_static':'static','calibrated_rolling_free':'free'}.get(controller,'charged')
            def corrected(inputs, setting):
                stats,_,_ = replay.dispatch(inputs[setting],event,tariff.cranes,due,mode!='static')
                return replay.prices(stats,tariff,mode)
            fixed = corrected(dated,trigger)
            settled = corrected(purged,trigger)
            menu = tuning[(tuning.scenario==scenario)&(tuning.controller==controller)]
            restricted = menu[menu.option!='off'] if controller!='no_weather' else menu
            forced = restricted.loc[restricted.cal_mean.idxmin(),'option']
            best = menu.loc[menu.cal_mean.idxmin(),'option']
            assert (revised.tuned_param==best).all()
            new = corrected(purged,best)
            np.testing.assert_allclose(new.cost,revised.cost,atol=1e-9,rtol=0)
            old_values = table[scenario][controller]
            assert abs(old_values['mean']-original.cost.mean())<1e-9
            row = dict(scenario=scenario,rule=controller,packages=len(original),historical_setting=trigger,
                       historical=old_values['mean'],historical_low=old_values['ci_low'],historical_high=old_values['ci_high'],
                       corrected_clock=fixed.cost.mean(),settled_fit=settled.cost.mean(),
                       changed_permissions=(dated[trigger]!=purged[trigger]).sum(),
                       restricted_setting=forced,restricted=corrected(purged,forced).cost.mean(),
                       final_setting=best,final=new.cost.mean())
            for col in ['cost_idle','cost_tardy','cost_mismatch','cost_restart','cost_cancel']:
                row['correction_'+col] = (fixed[col]-original[col]).mean()
            delta = sum(v for k,v in row.items() if k.startswith('correction_'))
            assert abs(delta-row['corrected_clock']+row['historical'])<1e-9
            rows.append(row)
    assert len(rows)==28
    pd.DataFrame(rows).to_csv(directory/'historical_comparison.csv',index=False,float_format='%.12g',lineterminator='\n')
    # Timestamp k=0 closes after one elapsed shift. Starts were absent from the historical busy counter.
    ctx = {k:np.zeros(60) for k in ['fx','p','p_lead','obs']}
    setup = old.Scenario('dry')
    tasks = old.reference_deadlines(ctx,old.standard_package(),setup,slack=1.5)
    dry = old.simulate(ctx,tasks,setup,old.rule_always_work(),planning='rolling_commit')
    assert (dry.makespan,dry.busy_blocks,dry.idle_blocks)==(11,10,50)
    actual = [dry.extra['finish'][t.name] for t in tasks]
    starts = [k+1-t.duration for k,t in zip(actual,tasks)]
    loads = [sum(start<=k<=end for start,end in zip(starts,actual)) for k in range(60)]
    assert sum(loads)==20 and sum(v>1 for v in loads)==8
    report = dict(last_zero_based_index=dry.makespan,elapsed=dry.makespan+1,recorded_busy=dry.busy_blocks,
                  recorded_idle=dry.idle_blocks,finish_index=actual,loads_through_completion=loads[:dry.makespan+1],
                  corrected_one_crane=replay.dry_deadlines(1)[0].tolist(),corrected_two_cranes=replay.dry_deadlines(2)[0].tolist())
    (directory/'historical_clock.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(report)


if __name__=='__main__':
    base, work = [Path(a).resolve() for a in sys.argv[1:3]]
    if len(sys.argv)==4:
        trial = Path(sys.argv[3]).resolve()
    else:
        trial = work/'historical'/'recovered'
        recover(base,trial)
    compare(base,work,trial)
