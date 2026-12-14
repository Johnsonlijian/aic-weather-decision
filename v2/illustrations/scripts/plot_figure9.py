"""Compare changes to existing slots with changes in delay accounting."""
import argparse
import os
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

os.environ.setdefault("SOURCE_DATE_EPOCH", "1797033600")

INK, GRAY, GRID = "#172832", "#53636D", "#DCE4E8"
BLUE, RED = "#095B78", "#A3451B"
PERIODS = (("First test", "TEST", "o", BLUE), ("Later test", "LATER", "s", RED))

mpl.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8.8, "text.color": INK,
    "axes.labelsize": 8.9, "axes.labelcolor": INK, "axes.edgecolor": GRAY,
    "axes.linewidth": .72, "axes.spines.top": False, "axes.spines.right": False,
    "axes.axisbelow": True, "axes.titlecolor": INK, "axes.titlesize": 9.7,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 8,
    "xtick.color": INK, "ytick.color": INK, "xtick.labelsize": 8.4, "ytick.labelsize": 8.3,
    "xtick.major.width": .7, "ytick.major.width": .7, "xtick.major.size": 3, "ytick.major.size": 0,
    "legend.fontsize": 8.5, "legend.frameon": False, "legend.handletextpad": .5,
    "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
    "svg.hashsalt": "coeng-r1-fig8", "path.simplify": False, "figure.dpi": 120,
})


def make_figure9(data, out_dirs):
    phase=pd.read_csv(data/'phase_aligned_results.csv')
    fee=pd.read_csv(data/'contract_delay_pricing.csv')
    step=pd.read_csv(data/'update_only.csv')
    def cols(table):
        return table.rename(columns={'mean_diff':'mean','ci_lo':'lo','ci_hi':'hi'}).set_index('period')
    def a(s):
        return cols(phase[phase.comparison.eq('revise_vs_honor_'+s)])
    def b(s,t='fixed_15ms'):
        return cols(fee[fee.tariff.eq(s) & fee.selection_mode.eq(t)])
    panels=[
        ('(a)  Continuation rule', [
           ('15 throughout',a('unadjusted_15_15')),
           ('20 at update',cols(step[step.contrast.eq('only_update20_minus_honor')])),
           ('20 at both',a('matched_15_20')),
           ('Start only, 15',a('startonly_15_inf')),
           ('Start, tuned',a('cal_tuned_13_vs_12_inf'))], (-1.05,2.48), [-1,0,1,2]),
        ('(b)  Delay charge (L/shift)', [
           ('Each task, 0.30',b('task_summed_0.30')),
           ('End, 0.30',b('makespan_0.30')),
           ('End, 1.00',b('makespan_1.00')),
           ('End, 2.40',b('makespan_2.40')),
           ('End, 0.30 tuned',b('makespan_0.30','cal_retuned'))],(-1.05,2.48),[-1,0,1,2])]
    fig=plt.figure(figsize=(7,3.03))
    for j,(title,rows,span,ticks) in enumerate(panels):
        ax=fig.add_axes([.144+j*.502,.229,.331,.637])
        ax.set_title(title,fontsize=9.7)
        ax.set_xlim(*span)
        ax.set_xticks(ticks)
        ax.set_ylim(-.55,4.55)
        ax.set_yticks(range(5),[name for name,_ in rows[::-1]])
        ax.spines['left'].set_visible(False)
        ax.grid(axis='x',color=GRID,lw=.65)
        ax.axvline(0,lw=.9,color=GRAY)
        for pos,(name,values) in enumerate(rows[::-1]):
            if pos%2==0:
                ax.axhspan(pos-.49,pos+.49,color='#F1F5F6',zorder=-4,lw=0)
            for offset,(_,key,marker,col) in zip((.14,-.14),PERIODS):
                v=values.loc[key]
                assert span[0]<v.lo<=v['mean']<=v.hi<span[1], (name,v.lo,v.hi)
                ax.errorbar(v['mean'],pos+offset,xerr=[[v['mean']-v.lo],[v.hi-v['mean']]],
                            fmt=marker,markersize=4.25,color=col,elinewidth=1.32,capsize=2,capthick=1)
    handles=[Line2D([],[],color=c,marker=m,lw=1.25,ms=4.3,label=n) for n,_,m,c in PERIODS]
    fig.text(.028,.046,'Revise minus honor (L per package)',fontsize=9)
    fig.legend(handles=handles,loc='lower right',ncol=2,bbox_to_anchor=(.99,.004),columnspacing=1.5)
    for d in out_dirs:
        d.mkdir(parents=True,exist_ok=True)
        for fmt in ('pdf','svg','png'):
            fig.savefig(d/f'Figure_9.{fmt}',dpi=360,facecolor='white')
    plt.close(fig)


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data",type=Path,required=True)
    ap.add_argument("--out",type=Path,nargs="+",required=True)
    args=ap.parse_args()
    make_figure9(args.data,args.out)
