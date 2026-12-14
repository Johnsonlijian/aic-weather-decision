"""Uncertainty of the frozen base trigger's affine cancellation-price contrast."""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import t

HERE = Path(__file__).resolve().parent
SEED = 20535
DRAWS = 20000
KEY = ["station", "epoch_start_hours"]


def effect(ab):
    # a is cost contrast when cancellation carries zero price; b is cancellations.
    a, b = ab[..., 0], ab[..., 1]
    crossing = np.full_like(a, np.nan)
    np.divide(-a, b, out=crossing, where=b>0)
    return np.stack([a + .5*b, a + 8*b, crossing], axis=-1)


def main():
    runs = pd.read_csv(HERE.parent / "package" / "selected_runs.csv")
    dates = pd.read_csv(HERE / "package_dates.csv")
    dates = dates.loc[dates.split.isin(["TEST", "LATER"]) & dates.synchronized_disjoint]
    common_sites = set.intersection(*[set(g.station) for _, g in dates.groupby(["split", "epoch_start_hours"])])
    rows, cohorts = [], []
    for period, group in runs[runs.scenario == "base"].groupby("split"):
        policy = group[group.controller == "calibrated"].set_index(KEY).sort_index()
        reference = group[group.controller == "no_weather"].set_index(KEY).sort_index()
        assert policy.index.equals(reference.index) and (reference.cancellations == 0).all()
        assert np.allclose(policy.cost_cancel, .5 * policy.cancellations)
        data = pd.DataFrame({"a": policy.cost - reference.cost - .5*policy.cancellations,
                             "b": policy.cancellations})
        for width in (7, 14, 30, 60):
            for offset in (0, width*12):
                labels = (data.index.get_level_values("epoch_start_hours") - offset) // (24*width)
                totals = data.groupby(labels).sum()
                counts = data.groupby(labels).size().to_numpy()
                k = len(counts)
                rng = np.random.default_rng(SEED)
                multiplicity = rng.multinomial(k, np.ones(k)/k, size=DRAWS)
                ab = (multiplicity @ totals.to_numpy()) / (multiplicity @ counts)[:, None]
                samples = effect(ab)
                point = effect(data.mean().to_numpy())
                for index, stat in enumerate(["delta_at_0.5", "delta_at_8", "crossing_price"]):
                    selected = samples[:,index]
                    valid = selected[np.isfinite(selected)]
                    low, high = np.quantile(valid, [.025, .975]) if len(valid) else (np.nan, np.nan)
                    rows.append({"period":period, "days":width, "offset_hours":offset, "clusters":k,
                                 "stat":stat, "point":point[index], "low":low, "high":high,
                                 "finite_bootstraps":len(valid), "draws":DRAWS,
                                 "mean_nonfee_difference":data.a.mean(), "mean_interruptions":data.b.mean()})
        eligible = dates.loc[(dates.split==period) & dates.station.isin(common_sites)].set_index(KEY)
        subset = data.loc[eligible.index].groupby("epoch_start_hours").mean()
        k = len(subset)
        ab = subset.mean().to_numpy()
        c_hat = effect(ab)
        loo_ab = (k * ab - subset.to_numpy()) / (k-1)
        loo = effect(loo_ab)
        half_factor = t.ppf(.975, k-1) / np.sqrt(k)
        # Fieller's inequality: (a+c*b)^2 <= t^2 Var(a+c*b) for cohort means.
        va, cov, vb = subset.a.var(), subset.cov().iloc[0,1], subset.b.var()
        w = half_factor ** 2
        second = ab[1]**2 - w*vb
        first = 2 * (ab[0]*ab[1] - w*cov)
        constant = ab[0]**2 - w*va
        discr = first**2 - 4*second*constant
        for idx, (price, stat) in enumerate([(0.5, "delta_at_0.5"), (8, "delta_at_8"), (None, "crossing_price")]):
            if price is None:
                low, high = np.nan, np.nan
                interval_type = "unbounded_or_disjoint_Fieller"
                if second > 0 and discr >= 0:
                    low, high = (-first-np.sqrt(discr))/(2*second), (-first+np.sqrt(discr))/(2*second)
                    interval_type = "bounded_Fieller"
            else:
                half = (subset.a + price*subset.b).std() * half_factor
                low, high = c_hat[idx]-half, c_hat[idx]+half
                interval_type = "cohort_t"
            cohorts.append({"period":period, "stations":len(common_sites), "disjoint_cohorts":k,
                            "stat":stat, "point":c_hat[idx], "low":low, "high":high,
                            "interval_type":interval_type, "leave_one_min":np.nanmin(loo[:,idx]),
                            "leave_one_max":np.nanmax(loo[:,idx])})
    grid = pd.DataFrame(rows)
    grid.to_csv(HERE/"fixed_trigger_cluster_sensitivity.csv", index=False, float_format="%.8f")
    pd.DataFrame(cohorts).to_csv(HERE/"fixed_trigger_balanced_sensitivity.csv", index=False, float_format="%.8f")
    print(grid.loc[(grid.days==30) & (grid.offset_hours==0)].round(3).to_string(index=False))
    print(pd.DataFrame(cohorts).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
