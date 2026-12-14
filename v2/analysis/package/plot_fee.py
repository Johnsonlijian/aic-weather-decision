"""Render controlled cancellation-fee comparison from paired package outcomes."""
from pathlib import Path
import sys
import pandas as pd

def lower_envelope(cal, maximum=8.0):
    intersections = {0., maximum}
    for left, a in cal.iterrows():
        for right, b in cal.iterrows():
            slope = a.cancellations - b.cancellations
            if left == right or abs(slope) < 1e-12:
                continue
            c = (b.intercept - a.intercept)/slope
            if 0 < c < maximum:
                intersections.add(c)
    breaks = sorted(intersections)
    pieces = []
    for lo, hi in zip(breaks[:-1], breaks[1:]):
        mid = .5*(lo + hi)
        winner = (cal.intercept + mid*cal.cancellations).idxmin()
        if pieces and pieces[-1][2] == winner:
            pieces[-1] = (pieces[-1][0], hi, winner)
        else:
            pieces.append((lo, hi, winner))
    return pieces


def main():
    root = Path(__file__).resolve().parent
    scores = pd.read_csv(root/"affine_package_costs.csv.gz")
    means = scores[scores.controller.eq("calibrated")].groupby(["split","option"])[["intercept","cancellations"]].mean()
    selection = lower_envelope(means.loc["CAL"])
    pd.DataFrame(selection,columns=["charge_from","charge_to","calibration_winner"]).to_csv(
        root/"fee_regimes.csv",index=False)
    sys.path.insert(0, str(root.parents[1] / "illustrations/scripts"))
    from journal_figures import fees
    fees()

if __name__ == "__main__":
    main()
