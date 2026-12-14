"""Reprice two fixed 15 m/s booking policies, by type of change.

From the archive root, run
    python -B analysis/review_closure/split_charges.py --out repriced
The main archive runner supplies explicit paths for the current working copy.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from advance_booking import load_packages, simulate
from reservation_check import scalar

SEED = 20536
DRAWS = 20000
T = 15.0
KEY = ["station", "epoch_start_hours"]
RATES = ((0, 0), (50, 0), (0, 50), (50, 50))  # hundredths of L


def replay(x, y, revise):
    """Require exact agreement of the independent serial and vectorized event loops."""
    frame, _ = simulate(x <= T, y, revise)
    values = frame[["withdraw_before_work", "interrupt_after_work",
                    "advance_bookings", "bookings", "idle_blocks", "exposed_blocks",
                    "tardy_blocks", "remaining_blocks", "unfinished_tasks"]].to_numpy().copy()
    values[:, 4] = 60 - values[:, 4]
    check = np.array([scalar(curve, realized, T, revise) for curve, realized in zip(x, y)])
    np.testing.assert_array_equal(check, values)
    if frame[["remaining_blocks", "unfinished_tasks"]].to_numpy().any():
        raise ValueError("A selected test path has unfinished tasks")
    np.testing.assert_array_equal(frame.cancel, frame.withdraw_before_work + frame.interrupt_after_work)
    if not revise and frame.cancel.any():
        raise ValueError("The honor policy cannot incur a change")
    return frame


def reprice(period, keys, x, y):
    if keys.duplicated(KEY).any():
        raise ValueError("Duplicate station and start")
    h = replay(x, y, False)
    a = replay(x, y, True)
    paths = keys[KEY].copy()
    paths.insert(0, "split", period)
    paths["group_30d"] = paths.epoch_start_hours // 720
    for name, frame in [("honor", h), ("revise", a)]:
        for col in ("exposed_blocks", "tardy_blocks", "idle_blocks"):
            paths[name + "_" + col] = frame[col].to_numpy()
    paths["withdrawals"] = a.withdraw_before_work.to_numpy()
    paths["interruptions"] = a.interrupt_after_work.to_numpy()
    avoided = h.exposed_blocks - a.exposed_blocks
    late = a.tardy_blocks - h.tardy_blocks
    idle = a.idle_blocks - h.idle_blocks
    np.testing.assert_array_equal(avoided, idle)
    # Integer hundredths of the reference loss L. Both schedules complete.
    gap = 2 * idle + 30 * late - 125 * avoided
    np.testing.assert_allclose(gap / 100, a.zero_fee - h.zero_fee, atol=1e-11, rtol=0)
    paths["nonfee_diff"] = gap.to_numpy() / 100
    groups = paths.groupby("group_30d", sort=True)
    sizes = groups.size().to_numpy()
    m = len(sizes)
    weights = np.random.default_rng(SEED).multinomial(m, np.full(m, 1 / m), size=DRAWS)
    denominator = weights @ sizes
    w, i = paths.withdrawals, paths.interruptions
    rows = []
    for cw, ci in RATES:
        difference = gap + cw * w + ci * i
        totals = difference.groupby(paths.group_30d, sort=True).sum().to_numpy()
        draws = (weights @ totals) / (100 * denominator)
        lo, hi = np.quantile(draws, [.025, .975])
        rows.append(dict(split=period, comparison="revise-honor", cutoff_ms=T,
                         packages=len(paths), time_groups=m, draws=DRAWS, seed=SEED,
                         withdrawal_fee=cw / 100, interruption_fee=ci / 100,
                         avoided_exposed_shifts=int(avoided.sum()), extra_tardy_task_shifts=int(late.sum()),
                         extra_idle_shifts=int(idle.sum()), withdrawals=int(w.sum()), interruptions=int(i.sum()),
                         nonfee_total_diff=gap.sum() / 100, fee_total=(cw * w.sum() + ci * i.sum()) / 100,
                         total_diff=difference.sum() / 100, mean_diff=difference.sum() / (100 * len(paths)),
                         lo=lo, hi=hi))
        if cw == ci == 50:
            paths["diff_at_half"] = difference.to_numpy() / 100
    return paths, rows


def main(args):
    cases, rows = [], []
    for period, keys, x, y, _ in load_packages(args.inputs, args.archive, args.dates):
        if period not in ("TEST", "LATER"):
            continue
        paths, values = reprice(period, keys, x, y)
        cases.append(paths)
        rows.extend(values)
    summary = pd.DataFrame(rows)
    details = pd.concat(cases, ignore_index=True)
    # When executed alongside booking_evidence.py, check the previously reported baseline.
    cost_path = args.out / "booking_paired_paths.csv"
    stat_path = args.out / "booking_inference.csv"
    if cost_path.is_file() and stat_path.is_file():
        reference = pd.read_csv(cost_path).query("comparison == 'revise-honor'")
        joined = details.merge(reference, on=["split", *KEY], how="outer", validate="one_to_one",
                               suffixes=("", "_ref"), indicator=True)
        if not joined._merge.eq("both").all():
            raise ValueError("Package keys do not agree with booking_paired_paths.csv")
        np.testing.assert_array_equal(joined.withdrawals + joined.interruptions, joined.excess_changes)
        for col in ("nonfee_diff", "diff_at_half"):
            np.testing.assert_allclose(joined[col], joined[col + "_ref"], rtol=0, atol=1e-8)
        ref = pd.read_csv(stat_path).query("comparison == 'revise-honor' and support == 'all'").set_index("split")
        current = summary.query("withdrawal_fee == 0.5 and interruption_fee == 0.5").set_index("split")
        np.testing.assert_allclose(current[["mean_diff", "lo", "hi"]].sort_index().values,
                                   ref[["diff_at_half", "lo", "hi"]].sort_index().values, rtol=0, atol=1e-9)
    args.out.mkdir(parents=True, exist_ok=True)
    for table, file in [(summary, "split_charges.csv"), (details, "split_charge_paths.csv")]:
        table.to_csv(args.out / file, index=False, float_format="%.12g", lineterminator="\n")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("outputs"))
    parser.add_argument("--archive", type=Path, default=Path("archive"))
    parser.add_argument("--dates", type=Path, default=Path("analysis/uncertainty/package_dates.csv"))
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())

