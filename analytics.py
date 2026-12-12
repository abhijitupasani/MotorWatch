"""Health score and anomaly detection."""
import numpy as np


def is_unusual(r, load):
    currents = [r["R"], r["Y"], r["B"]]
    expected_temp = 40 + 70 * (max(currents) / 14.5) ** 2
    expected_current = 14.5 * load / 100
    row = np.array([
        np.mean(currents) - expected_current,
        max(currents) - min(currents),
        max(r["temp"] - expected_temp, 0),
        r["vibration"],
        415 - r["voltage"],
    ])
    thresholds = np.array([0.75, 1.8, 15.0, 1.8, 20.0])
    return bool(np.any(np.abs(row) > thresholds))


def health_score(r):
    """Simple, explainable score: points are lost for each reading that drifts."""
    currents = [r["R"], r["Y"], r["B"]]
    penalty = (max(r["temp"] - 100, 0) * 1.2
               + max(r["vibration"] - 1.2, 0) * 18
               + max(max(currents) - 14.5, 0) * 8
               + max(max(currents) - min(currents) - 1, 0) * 3
               + max(395 - r["voltage"], 0) * 0.8)
    return int(round(max(100 - penalty, 0)))
