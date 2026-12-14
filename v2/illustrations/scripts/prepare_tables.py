"""Assemble tables and the paired package figure using the revision outputs."""
from pathlib import Path
import pandas as pd
import numpy as np
root=Path(__file__).resolve().parents[1]
data=root.parent/"analysis"
dst=root/"derived"
means=pd.read_csv(data/"package/scenario_means.csv")
ci=pd.read_csv(data/"uncertainty/cluster_sensitivity.csv")
fee=pd.read_csv(data/"package/cancellation_sensitivity.csv")
D=pd.read_csv(dst/"detectors.csv")
R=pd.read_csv(dst/"economic_value.csv")
def lines(name, rows):
    (dst/name).write_text("\n".join(" & ".join(row)+r" \\" for row in rows)+"\n",encoding="utf-8")
lines("detector.tex",[[f"{a.limit:g}",f"{a.events:,}"]+[f"{100*v:.1f}" for v in (a.event_rate,a.action,a.miss_event,a.false_nonevent,a.false_all)] for a in D[D.period=="First"].itertuples()])
pol=["Fixed limit","Tuned gust","Calibrated"]
win=[]
for r in [.05,.1,.2,.4,.6]:
    sub=R[(R.r==r)&(R.limit==12)&(R.period=="First")].set_index("policy")
    win.append([f"{r:.2f}",f"{sub.raw_cut.iloc[0]:.2f}"]+[f"{sub.loc[p,'expense']:.4f}" for p in pol]+[f"{sub.loc[p,'value']:.3f}" for p in pol])
lines("window_expense.tex",win)
S=["base","slack_resources","high_adjustment_cost","weak_weather_impact"]
Sname=["Base","Extra crane","High adjustment cost","Weak weather impact"]
def get(split,s,policy):
    return means[(means.split==split)&(means.scenario==s)&(means.controller==policy)].iloc[0]
def conf(split,s,policy,ref="no_weather",days=7):
    return ci[(ci.period==split)&(ci.scenario==s)&(ci.policy==policy)&(ci.reference==ref)&(ci.days==days)&(ci.origin_offset_hours==0)].iloc[0]
tab=[]
for s,n in zip(S,Sname):
    for policy,label in [("no_weather","Ignore forecast"),("operating_limit","Fixed limit"),("tuned_threshold","Tuned gust"),("calibrated","Calibrated"),("calibrated_static","Keep task"),("calibrated_rolling_free","Waive fee")]:
        a=get("TEST",s,policy); l=get("LATER",s,policy)
        pick=a.tuned_param
        pick={"off":"Off","g12":"12 m/s","g15":"15 m/s","g18":"18 m/s","g21":"21 m/s"}.get(pick,pick.lstrip("p"))
        tab.append([n if policy=="no_weather" else "",label,pick,f"{a.cal_mean:.2f}",f"{a.cost:.2f}",f"{a.cost-get('TEST',s,'no_weather').cost:+.2f}",f"{l.cost:.2f}",f"{l.cost-get('LATER',s,'no_weather').cost:+.2f}"])
    tab[-1][-1]+=r" \rule[-3pt]{0pt}{1ex}"
lines("package_means.tex",tab)
breaks=[]
for s,n in zip(S,Sname):
    for split,period in [("TEST","First"),("LATER","Later")]:
        a=get(split,s,"tuned_threshold_forced");b=get(split,s,"calibrated_forced")
        fields=["cost_idle","cost_cancel","cost_tardy","cost_mismatch","cost_restart","cost"]
        breaks.append([n if split=="TEST" else "",period]+[f"{a[v]-b[v]:+.2f}" for v in fields]+[f"{a.cancellations-b.cancellations:+.2f}"])
lines("package_components.tex",breaks)

from journal_figures import package_costs
package_costs()
