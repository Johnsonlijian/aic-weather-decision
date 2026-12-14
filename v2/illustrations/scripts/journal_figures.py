"""Redraw Figures 1 to 7 from the freshly generated numerical outputs.
Run python illustrations/scripts/journal_figures.py from the package root.
Only figure files are written. No outcome is recomputed by this renderer.
"""
from pathlib import Path
import argparse
import os
import numpy as np
import pandas as pd
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter
from matplotlib.patches import Rectangle

BASE = Path(__file__).resolve().parents[2]
P = argparse.ArgumentParser(description=__doc__)
P.add_argument("--root", type=Path, default=BASE, help="Root with analysis/ and illustrations/derived/")
P.add_argument("--out", type=Path, help="Instead export all formats to one folder with pdf, png, svg subfolders")
args = P.parse_args() if __name__ == "__main__" else P.parse_args([])
root = args.root
derived = root / "illustrations/derived"
packages = root / "analysis/package"
uncertainty = root / "analysis/uncertainty"
booking = root / "analysis/review_closure"
ink, gray, grid = "#172832", "#53636D", "#DCE4E8"
blue, red = "#095B78", "#A3451B"
periods = (("First", "TEST", "o", blue, "-"), ("Later", "LATER", "s", red, (0, (4, 2.1))))
mpl.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9.1, "text.color": ink,
    "axes.labelsize": 9.2, "axes.labelcolor": ink, "axes.edgecolor": gray,
    "axes.linewidth": .72, "axes.spines.top": False, "axes.spines.right": False,
    "axes.axisbelow": True, "axes.titlecolor": ink, "axes.titlesize": 10,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 9,
    "xtick.color": ink, "ytick.color": ink, "xtick.labelsize": 8.6, "ytick.labelsize": 8.6,
    "xtick.major.width": .7, "ytick.major.width": .7, "xtick.major.size": 3, "ytick.major.size": 3,
    "legend.fontsize": 8.8, "legend.frameon": False, "legend.handletextpad": .55,
    "legend.handlelength": 2.4, "legend.columnspacing": 1.6, "legend.borderaxespad": 0,
    "lines.linewidth": 1.5, "lines.markersize": 4.5, "lines.markeredgewidth": 1.1,
    "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
    "svg.hashsalt": "coeng-r1", "path.simplify": False, "figure.dpi": 120,
})
os.environ.setdefault("SOURCE_DATE_EPOCH", "1797033600")

def save(fig, n, dest_override=None):
    folder = packages if n == 6 else root / "illustrations/figures"
    for fmt in ("pdf", "svg", "png"):
        dest = args.out / fmt if args.out else (dest_override or folder)
        dest.mkdir(parents=True, exist_ok=True)
        fig.savefig(dest / f"Figure_{n}.{fmt}", dpi=360, facecolor="white")
    plt.close(fig)

def title(ax, text):
    ax.set_title(text, loc="left")

def gridlines(ax, axis="y"):
    ax.grid(axis=axis, color=grid, lw=.55)

def legend_tests(fig, xy=(.5, .01), markers=False):
    lines = [Line2D([], [], color=c, marker=m, linestyle="None" if markers else ls,
                    mfc=c if markers else "white", ms=4.5, label=name+" test")
             for name, _, m, c, ls in periods]
    fig.legend(handles=lines, loc="lower center", bbox_to_anchor=xy, ncol=2)

def one(table, **conditions):
    subset = table
    for col, value in conditions.items():
        subset = subset[subset[col].eq(value)]
    if len(subset) != 1:
        raise ValueError(f"Expected one row for {conditions}, found {len(subset)}")
    return subset.iloc[0]

def interval(ax, y, point, left, right, color, marker):
    if not left <= point <= right:
        raise ValueError(f"Invalid interval {left}, {point}, {right}")
    ax.errorbar(point, y, xerr=[[point-left], [right-point]], color=color, marker=marker,
                ms=4.1, lw=1.25, capsize=2.3, mew=1, zorder=4)

def design():
    # A time-ordered matrix separates forecasts from observations on the same day.
    fig = plt.figure(figsize=(7, 3.92))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set(xlim=(0, 504), ylim=(282.24, 0))
    ax.set_axis_off()
    def words(x, y, value, size=9.4, color=ink, bold=False):
        ax.text(x, y, value, ha="left", va="center", color=color, size=size,
                weight="bold" if bold else "normal")
    def line(x, y, width, color=grid, lw=.8):
        ax.plot([x, x+width], [y, y], lw=lw, color=color, solid_capstyle="butt")
    def column(x, y, heading, details, c):
        line(x, y, 238, c, 1.7)
        words(x, y+13, heading, 10.4, c, True)
        for i, row in enumerate(details):
            words(x, y+29+13*i, row)
    column(6, 3, "Verification  ·  station gusts", [
        "Find the maximum of 12 hourly peaks.",
        "Score a station event above the threshold.",
        "Reveal the peak after the decision."], gray)
    column(260, 3, "Planning  ·  archived forecasts", [
        "Use the latest run at least 4 h old.",
        "Use the grid cell nearest the station.",
        "Take the peak available for each shift."], blue)
    ax.add_patch(Rectangle((6, 73), 492, 49, lw=0, fc="#EDF3F5"))
    words(15, 87, "June 2021–Dec 2023", 9.6, blue, True)
    words(15, 106, "Fit event probabilities.")
    words(174, 87, "2024", 9.6, blue, True)
    words(174, 106, "Tune triggers by cost.")
    words(328, 87, "Jan 2025–Aug 2026", 9.6, blue, True)
    words(328, 106, "Test without refitting.")
    for x in (162, 315):
        ax.plot([x, x], [81, 114], lw=.8, color="#B4C3CA")
    def arrow(x0,y0,x1,y1):
        ax.annotate("",(x1,y1),(x0,y0),arrowprops=dict(arrowstyle="-|>",shrinkA=0,shrinkB=0,lw=.95,color=gray))
    for x in (125,379):
        ax.plot([x,252],[65,65],lw=.8,color=gray)
        arrow(x,123,x,149)
    for x in (162,315):
        arrow(x-9,97,x+8,97)
    arrow(252,65,252,72)
    ax.text(252,136,"Evaluate both decisions",ha="center",va="center",color=ink,weight="bold",size=10)
    column(6, 151, "One 12-hour window", [
        "Retain the window or defer work.",
        "A new window starts every 6 h.",
        "Count missed events and false alarms.",
        "Price the decision per window."], blue)
    column(260, 151, "One 30-day work package", [
        "Dispatch at shift start, or book ahead.",
        "Keep or change the same initial booking.",
        "Track attempts, fees and late tasks over",
        "60 consecutive shifts of 12 h each."], blue)
    line(6, 238, 492, gray, .75)
    words(6, 254, "First test", 9.6, blue, True)
    words(6, 271, "Jan–Sep 2025   /   309 packages")
    words(260, 254, "Later test", 9.6, red, True)
    words(260, 271, "Oct 2025–Aug 2026   /   476 packages")
    save(fig, 1)

def verification():
    r = pd.read_csv(derived / "reliability.csv")
    month = pd.read_csv(derived / "months.csv")
    assert month.month.tolist() == pd.period_range("2025-01", "2026-08", freq="M").astype(str).tolist()
    assert month.period.tolist() == ["First"]*9 + ["Later"]*11
    fig, (a, b) = plt.subplots(1, 2, figsize=(7, 3.02), gridspec_kw={"width_ratios":[1, 1.16]})
    fig.subplots_adjust(left=.088, right=.966, bottom=.197, top=.873, wspace=.353)
    title(a, "(a) Reliability at 12 m/s")
    title(b, "(b) Monthly forecast skill")
    a.set_aspect("equal", adjustable="box")
    a.plot([0,1], [0,1], ls=":", color=gray, lw=1.25, zorder=1)
    b.axvline(8.5, color=gray, ls=":", lw=1.1)
    gridlines(b)
    for name, _, m, c, ls in periods:
        s = r[r.period == name]
        t = month[month.period == name]
        assert s.n.sum() == t.n.sum()
        a.plot(s.forecast, s.observed, ms=4.3, marker=m, mfc="white",
               color=c, ls=ls, lw=1.3, label=name+" test")
        b.plot(t.index, t.bss, ms=3.9, marker=m, mfc="white", color=c, ls=ls, lw=1.4)
    a.set(xlabel="Mean forecast probability", ylabel="Observed event fraction", xlim=(-.035,1.035),
          ylim=(-.035,1.035), xticks=np.linspace(0,1,6), yticks=np.linspace(0,1,6))
    a.legend(loc="upper left", fontsize=8.4)
    b.set(xlim=(-.6,19.6), xlabel="Forecast month", ylabel="Brier skill score")
    b.set_xticks([0, 6, 12, 19], ["Jan 2025", "Jul", "Jan 2026", "Aug"])
    ymax = .2*np.ceil((month.bss.max()+.025)/.2)
    assert month.bss.min() > 0
    b.set_ylim(0, ymax)
    a.plot([.38,.51],[.099,.099],ls=":",color=gray,lw=1.25,transform=a.transAxes)
    a.text(.544,.099,"Ideal",fontsize=8.4,ha="left",va="center",color=gray,transform=a.transAxes)
    b.set_yticks(np.arange(0, ymax+.01, .2))
    save(fig, 2)

def performance():
    det = pd.read_csv(derived / "detectors.csv")
    values = pd.read_csv(derived / "economic_value.csv")
    fig, axes = plt.subplots(2, 2, figsize=(7, 4.95), sharex=True)
    fig.subplots_adjust(left=.122, right=.974, bottom=.139, top=.853, hspace=.39, wspace=.297)
    for j, lim in enumerate([12,20]):
        sub = values[(values.limit == lim)&(values.period == "First")]
        a, b = axes[:, j]
        rate = one(det, limit=lim, period="First").event_rate
        steps = np.arange(1,100)/100
        ref = np.minimum(steps, rate)
        a.plot(steps, ref, color="#727E83", lw=1.15, ls="-.", label="Best constant")
        b.set_yscale("symlog", linthresh=1, linscale=.8)
        b.axhline(0, color=gray, lw=.9)
        for name, color, ls, width in [("Calibrated",blue,"-",1.8),
                                        ("Tuned gust",red,(0,(3.2,2)),1.35),
                                        ("Fixed limit",ink,":",1.45)]:
            q = sub[sub.policy == name].sort_values("r")
            np.testing.assert_allclose(q.r, steps)
            np.testing.assert_allclose(q.value, (ref-q.expense)/(ref-steps*rate), atol=1e-9)
            # Export coordinates on a common decimal grid well below any displayable resolution.
            # This removes machine-dependent, last-bit CSV roundoff during rasterization only.
            a.plot(steps, np.round(q.expense, 10), c=color, ls=ls, lw=width, label=name)
            b.plot(steps, np.round(q.value, 10), c=color, ls=ls, lw=width)
        title(a, f"({'ab'[j]}) Expense at {lim} m/s")
        title(b, f"({'cd'[j]}) Value at {lim} m/s")
        for panel in (a,b):
            gridlines(panel)
            panel.set_xlim(0,1)
            panel.set_xticks(np.linspace(0,1,6))
        a.set_ylim(0, sub.expense.max()*1.08)
        a.yaxis.set_major_locator(mpl.ticker.MaxNLocator(nbins=4))
        low = min(-1.25, values[values.period.eq("First")].value.min()*1.38)
        b.set_ylim(low, 1.1)
        ticks = [t for t in (-10000,-1000,-100,-10,-1,0,1) if t >= low]
        b.set_yticks(ticks)
        b.yaxis.set_major_formatter(FuncFormatter(lambda x,pos: f"{x:g}".replace("-","−")))
        b.yaxis.set_minor_locator(mpl.ticker.NullLocator())
        # The two scales meet at -1. The last point has r=0.99, not 1.
        end = one(sub, policy="Fixed limit", r=.99)
        b.annotate(f"{end.value:.1f}".replace("-","−"),(.99,end.value),xytext=(-6,1),textcoords="offset points",ha="right",fontsize=8.6,color=ink)
        b.axhline(-1,color=gray,lw=.65,ls=(0,(2,3)))
        a.xaxis.set_major_formatter(FuncFormatter(lambda x,pos:f"{x:g}"))
        a.set_xticks([0,.2,.4,.6,.8,.99])
        b.set_xticks([0,.2,.4,.6,.8,.99])
    axes[0,0].set_ylabel("Expense per window (L)")
    axes[1,0].set_ylabel("Relative economic value")
    fig.supxlabel("Cost of deferral / loss on exceedance", y=.012, fontsize=9.4)
    fig.legend(*axes[0,0].get_legend_handles_labels(), ncol=4, loc="upper center", bbox_to_anchor=(.51,.997))
    save(fig, 3)

def transfer():
    det = pd.read_csv(derived / "detectors.csv")
    fig, axes = plt.subplots(1, 2, figsize=(7, 2.55),sharey=True)
    fig.subplots_adjust(left=.105, right=.971, bottom=.23, top=.84, wspace=.20)
    # Connect the two tests at each observed limit. No interpolation between distinct tasks.
    for j, field in enumerate(["miss_event","false_nonevent"]):
        ax=axes[j]
        for i,lim in enumerate([20,16.5,13,12,9]):
            q=det[det.limit.eq(lim)].set_index("period").loc[["First","Later"]]
            np.testing.assert_allclose((1-q.event_rate)*q.false_nonevent,q.false_all,atol=1e-12)
            vals=100*q[field].values
            ax.plot(vals,[i,i],color="#899BA6",lw=1.35)
            for k,(label,_,m,c,_) in enumerate(periods):
                ax.plot(vals[k],i,marker=m,ms=5.6 if k==0 else 3.7,mec=c,mfc='white' if k==0 else c,zorder=4)
        ax.set_yticks(range(5),["20","16.5","13","12","9"])
        ax.set_ylim(-.52,4.52)
        ax.set_xlim([(-2,76),(-.8,25)][j])
        ax.set_xticks([[0,20,40,60],[0,5,10,15,20,25]][j])
        ax.set_xlabel(["Missed / event windows (%)","Deferred / event-free windows (%)"][j])
        ax.tick_params(axis="y", length=0)
        ax.spines["left"].set_visible(False)
        title(ax,["(a) Missed events","(b) False alarms"][j])
        gridlines(ax,"x")
    axes[0].set_ylabel("Station limit (m/s)")
    fig.legend(handles=[Line2D([],[],marker=m,ms=4.8,mfc=("white" if k==0 else c),mec=c,lw=0,label=label+" test") for k,(label,_,m,c,_) in enumerate(periods)],
               ncol=2,loc="upper right",bbox_to_anchor=(.988,1.001),handlelength=.86,columnspacing=1.1,fontsize=8.35)
    save(fig, 4)

def package_costs():
    s = pd.read_csv(packages / "scenario_means.csv")
    full = pd.read_csv(uncertainty / "cluster_sensitivity.csv")
    common = pd.read_csv(uncertainty / "balanced_disjoint_sensitivity.csv")
    scenarios = ["base", "slack_resources", "high_adjustment_cost", "weak_weather_impact"]
    labels = ["Base", "Extra crane", "High fee + rework", "Weak impact"]
    fig, axes = plt.subplots(1, 3, sharey=True, figsize=(7,2.48))
    fig.subplots_adjust(left=.181, right=.975, top=.827, bottom=.315, wspace=.218)
    a,b,c = axes
    ends = []
    for k, (name, split, marker, color, ls) in enumerate(periods):
        for i, scenario in enumerate(scenarios):
            y = 3-i+(.154 if k==0 else -.154)
            cond = dict(split=split, scenario=scenario)
            cost = one(s, **cond, controller="calibrated").cost
            base = one(s, **cond, controller="no_weather").cost
            a.plot([cost,base], [y,y], c=color, lw=1.1)
            a.plot(base, y, marker=marker, ms=6.2, mec=color, mfc="white", mew=1)
            a.plot(cost, y, marker=marker, ms=3.8, mec="white", mew=.5, mfc=color)
            pair = dict(period=split, scenario=scenario, policy="calibrated", reference="no_weather")
            f = one(full, **pair, days=7, origin_offset_hours=0)
            m = one(common, **pair)
            np.testing.assert_allclose(f["mean"], cost-base, atol=1e-6)
            if i == 0:
                np.testing.assert_allclose([f["mean"],f.low,f.high,m["mean"],m.cohort_t_low,m.cohort_t_high],
                    [[-1.32,-2.50,-.32,-1.25,-2.81,.32],[-1.89,-2.93,-.93,-1.58,-2.74,-.42]][k],atol=.00501)
            interval(b, y, f["mean"], f.low, f.high, color, marker)
            interval(c, y, m["mean"], m.cohort_t_low, m.cohort_t_high, color, marker)
            ends.extend([f.low, f.high, m.cohort_t_low, m.cohort_t_high])
    a.set_yticks([3,2,1,0], labels)
    a.set_ylim(-.49,3.49)
    a.xaxis.set_major_locator(mpl.ticker.MaxNLocator(nbins=4, steps=[1,2,2.5,5,10]))
    low, high = np.floor(min(ends))-.22, np.ceil(max(ends))+.22
    for ax in (b,c):
        ax.set_xlim(low, high)
        step = 2 if high-low > 4.7 else 1
        ax.set_xticks(np.arange(np.ceil(low/step)*step, high, step))
        ax.axvline(0, color=gray, lw=1.05)
    for j, ax in enumerate(axes):
        title(ax, ("(a) Mean cost", "(b) All packages", "(c) Matched dates")[j])
        ax.set_xlabel(("Cost per package (L)", "Difference (L)", "Difference (L)")[j], fontsize=8.9)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y",length=0, pad=5)
        ax.tick_params(axis="x",pad=2)
        gridlines(ax,"x")
    handles = [
        Line2D([],[],ls="None",marker=marker,color=color,ms=4.5,label=name+" test")
        for name,_,marker,color,_ in periods]
    handles.extend([Line2D([],[],ls="None",marker="o",mec=ink,mfc=face,ms=5,label=label)
                    for face,label in [(ink,"Selected rule (a)"),("white","Ignore forecast (a)")]])
    fig.legend(handles=handles,ncol=4,loc="lower center",bbox_to_anchor=(.5,.009),
               handlelength=.95, columnspacing=1.8, fontsize=8.65)
    save(fig,5)

def fees():
    scores = pd.read_csv(packages / "affine_package_costs.csv.gz")
    s = scores[scores.controller.eq("calibrated")]
    means = s.groupby(["split","option"])[["intercept","cancellations"]].mean()
    regimes = pd.read_csv(packages / "fee_regimes.csv")
    bands = pd.read_csv(uncertainty / "fixed_trigger_cluster_sensitivity.csv")
    assert regimes.calibration_winner.tolist() == ["p0.5","p0.7","off"]
    np.testing.assert_allclose(regimes.charge_from, [0,.9053669724770631,2.6216197183098613])
    np.testing.assert_allclose(regimes.charge_to, [.9053669724770631,2.6216197183098613,8])
    tune = means.loc["CAL"]
    for entry in regimes.itertuples():
        chosen = tune.loc[entry.calibration_winner]
        for fee in (entry.charge_from, entry.charge_to):
            np.testing.assert_allclose(chosen.intercept+fee*chosen.cancellations,
                (tune.intercept+fee*tune.cancellations).min(),atol=1e-9)
    comparator=pd.read_csv(booking/"shift_comparators.csv")
    fig, all_axes = plt.subplots(2,2,figsize=(7,4.78),sharey="row")
    axes=all_axes[1]
    fig.subplots_adjust(left=.096,right=.985,top=.920,bottom=.193,wspace=.092,hspace=.55)
    extremes = [0.]
    for k,(name, split, marker, color, ls) in enumerate(periods):
        ax = axes[k]
        test = means.loc[split]
        fixed, base = test.loc["p0.5"], test.loc["off"]
        assert np.isclose(base.cancellations,0) and fixed.cancellations > 0
        gap = fixed.intercept-base.intercept
        zero = -gap/fixed.cancellations
        n = len(s[(s.split == split) & (s.option == "off")])
        assert n == [309,476][k]
        np.testing.assert_allclose(zero,[2.65,2.01][k],atol=.00501)
        up=all_axes[0,k]
        title(up,f"({'ab'[k]}) {name} test, {n} packages")
        title(ax,f"({'cd'[k]}) {name} test, wider fee range")
        gridlines(up)
        up.axhline(0,linewidth=.85,color=gray)
        for j,(ref,col,marker,style) in enumerate([("blind",blue,"o","-"),("keep",red,"s","--")]):
            a=one(comparator,period=split,reference=ref,fee=0,support="all")
            np.testing.assert_allclose(a.extra,fixed.cancellations)
            np.testing.assert_allclose(a.crossing,-a["mean"]/a.extra,rtol=1e-9)
            if ref=="blind":np.testing.assert_allclose(a.crossing,zero)
            xf=np.array([0,3.2])
            up.plot(xf,a["mean"]+a.extra*xf,color=col,ls=style,lw=1.65)
            up.plot(a.crossing,0,marker=marker,mfc="white",mec=col,ms=5.25,zorder=4)
            up.annotate(f"{a.crossing:.2f}",(a.crossing,0),xytext=(-7,10) if j==1 else (6,-16),textcoords="offset points",color=col,fontsize=9,ha="center",weight="bold")
        up.set(xticks=[0,1,2,3],yticks=[-2,-1,0,1,2,3],ylim=(-2.95,3.28),xlim=(-.08,3.32))
        gridlines(ax)
        ax.axhline(0, color=gray, lw=.85)
        x = np.array([0,8])
        ax.plot(x, gap+x*fixed.cancellations, c=blue, lw=1.75)
        for part in regimes.itertuples():
            x = np.array([part.charge_from, part.charge_to])
            param = test.loc[part.calibration_winner]
            y = param.intercept-base.intercept+x*param.cancellations
            extremes.extend(y)
            ax.plot(x,y,c=ink,ls=(0,(4,1.6,1,1.6)),lw=1.8)
        for fee, stat in [(.5,"delta_at_0.5"),(8.,"delta_at_8")]:
            r = one(bands,days=30,offset_hours=0,period=split,stat=stat)
            np.testing.assert_allclose(r.point,gap+fee*fixed.cancellations,atol=1e-6)
            np.testing.assert_allclose(r.point, ([-1.32,-1.89] if fee==.5 else [3.27,7.50])[k],atol=.00501)
            ax.errorbar(fee,r.point, yerr=[[r.point-r.low],[r.high-r.point]],color=blue,fmt="o",
                        ms=4.4,capsize=3.2,lw=1.22,zorder=5)
            extremes.extend([r.low,r.high])
        ax.set_xlim(-.28,8.45)
        ax.set_xticks([0,2,4,6,8])
        for step in regimes.charge_from.tolist()[1:]:
            ax.axvline(step,ls=":",lw=.95,color=gray,zorder=0)
        for where,txt in [(.34,"0.50"),(1.76,"0.70"),(5.04,"Off")]:
            ax.text(where,.94,txt,ha="center",va="top",transform=ax.get_xaxis_transform(),color=ink,fontsize=8.5)
        ax.text(4.9,.765,"2024 choice",ha="center",va="top",transform=ax.get_xaxis_transform(),fontsize=8.5,color=gray)
    low = min(-3.7,min(extremes)-.45)
    high = max(8.7,max(extremes)+.72)
    axes[0].set_ylim(low,high)
    axes[0].set_yticks([-2,0,4,8,12])
    fig.supylabel("Mean cost difference (L/package)",x=.004,y=.54,fontsize=9.5)
    fig.supxlabel("Fee per interruption (L)", y=.09, fontsize=9.5)
    fig.legend(handles=[
        Line2D([],[],color=blue,marker="o",mfc="white",label="0.50 vs. ignore"),
        Line2D([],[],color=red,marker="s",mfc="white",ls="--",label="0.50 vs. keep active"),
        Line2D([],[],color=ink,ls="-.",label="Reselected vs. ignore")],
        ncol=3,loc="lower center",bbox_to_anchor=(.52,.002))
    save(fig,6)

def reservations(data=None, out=None):
    booking = Path(data) if data is not None else root / "analysis/review_closure"
    trace = pd.read_csv(booking / "advance_trace.csv")
    assert len(trace)==2 and trace.station.eq(242).all() and trace.task.eq("crane_erect").all()
    assert trace.action.tolist()==["book","withdraw"] and trace.cutoff.eq("g15").all()
    assert trace.scheduled_utc.nunique()==1
    start = pd.Timestamp(trace.scheduled_utc.iloc[0])
    assert start == pd.Timestamp("2025-01-03 12:00:00+00:00")
    trigger = int(trace.cutoff.iloc[0][1:])
    fig, (a,b) = plt.subplots(1,2,figsize=(7,3.29),gridspec_kw={"width_ratios":[1,1.06]})
    fig.subplots_adjust(left=.087,right=.975,top=.847,bottom=.30,wspace=.53)
    title(a,"(a) Three shifts at station 242")
    title(b,"(b) Task completion shifts")
    gridlines(a)
    a.axhline(trigger, color=gray, ls="--", lw=1)
    a.text(2.025,trigger+.54,f"Cutoff {trigger} m/s",ha="right",color=gray,fontsize=8.5)
    for i, row in enumerate(trace.itertuples()):
        x = np.arange(3)
        y = np.array([float(v) for v in row.forecast_maxima_ms.split(";")])
        np.testing.assert_allclose(y,[[10.921396,6.317122,8.100339],
                                     [15.100257,6.818502,8.900001]][i],rtol=0,atol=5.1e-7)
        col = [blue,red][i]
        a.plot(x,y,marker="os"[i],ms=4.4,mfc="white" if i==0 else col,ls=periods[i][4],
               color=col,lw=1.4,label=["03 Jan 00:00","03 Jan 12:00"][i],zorder=3)
        a.annotate(f"{y[0]:.2f}",xy=(0,y[0]),xytext=(0,7 if i else -20),ha="left",va="bottom" if i else "top",
                   textcoords="offset points",fontsize=8.6,weight="bold",color=col)
    a.set_ylabel("Maximum forecast gust (m/s)")
    a.set_ylim(4,18.7)
    a.set_yticks([4,8,12,16])
    a.set_xlim(-.15,2.17)
    a.set_xticks(np.arange(3),[(start+pd.Timedelta(hours=12*i)).strftime("%d Jan\n%H:%M") for i in range(3)])
    a.set_xlabel("Shift start in January 2025 (UTC)",fontsize=8.8)
    tasks=pd.read_csv(booking/"task_paths.csv")
    ex=tasks.query("period=='TEST' and station==242 and epoch_start_hours==482136 and task>=3")
    np.testing.assert_array_equal(ex.task, np.arange(3,11))
    assert pd.to_datetime(482136+12*(ex.honor_first_attempt.iloc[0]-1),unit="h",utc=True)==start
    assert ex.extra_lateness.sum()==18 and ex.avoided.sum()==8
    yy=np.arange(8)
    gridlines(b,'x')
    b.hlines(yy,ex.honor_finish,ex.revise_finish,color=gray,linewidth=1.15)
    b.plot(ex.honor_finish,yy,'o',ms=4.7,c=blue,mfc='white',label='Honor')
    b.plot(ex.revise_finish,yy,'s',ms=4.3,c=red,label='Revise')
    b.set_yticks(yy,ex.name.str.replace("Crane erection","Erection"))
    b.set(xlim=(19.5,39.5),ylim=(7.6,-.6),xticks=[20,24,28,32,36,38])
    b.set_xlabel("Completion shift in the 30-day package",fontsize=8.8)
    for axis,x in [(a,.257),(b,.78)]:
        fig.legend(*axis.get_legend_handles_labels(),ncol=2,loc="lower center",bbox_to_anchor=(x+.002,.009),
                   handlelength=1.35,columnspacing=.95,fontsize=8.5)
    save(fig,7,out)

if __name__ == "__main__":
    for f in (design,verification,performance,transfer,package_costs,fees,reservations):
        f()
