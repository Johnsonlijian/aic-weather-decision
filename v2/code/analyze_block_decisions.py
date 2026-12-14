"""Raw forecast trigger helpers for window verification."""
import numpy as np

def tuned_raw_curve(x_cal: np.ndarray, y_cal: np.ndarray, grid: int = 201) -> dict:
    """Precompute the calibration-split expense ingredients for every candidate.

    For a candidate raw threshold t the expense at cost-loss ratio r is
    ``r * P(action) + P(event and not action)``, which depends on t only through
    ``P(action)`` and ``P(event and action)``.  Both are computed once here so
    that sweeping r costs nothing rather than re-scanning the grid each time.
    """
    cand = np.unique(np.quantile(x_cal, np.linspace(0.0, 1.0, grid)))
    s_cal = float(y_cal.mean())
    pos = y_cal == 1
    ar = np.array([float((x_cal >= t).mean()) for t in cand])
    joint = np.array([float(((x_cal >= t) & pos).mean()) for t in cand])
    return {"candidates": cand, "action_rate": ar, "joint": joint, "base_rate": s_cal}


def pick_tuned_threshold(curve: dict, r: float) -> float:
    """Argmin of the calibration expense at ratio r, from precomputed arrays."""
    if curve["candidates"].size == 0:
        return float("nan")
    expense = r * curve["action_rate"] + (curve["base_rate"] - curve["joint"])
    return float(curve["candidates"][int(np.argmin(expense))])
