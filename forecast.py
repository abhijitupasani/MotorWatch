"""Deep monitoring: find slow trends and estimate the days left."""
from datetime import date, timedelta

import numpy as np

# name: (healthy value, normal noise, maintenance limit, failure level, unit, likely cause, action)
CHECKS = {
    "vibration": (0.9, 0.05, 1.8, 4.5, "mm/s", "Bearing wear", "Inspect and replace bearings"),
    "temp": (90.0, 0.8, 120.0, 140.0, "°C", "Cooling path clogging", "Clean fins, fan and air path"),
    "imbalance": (0.15, 0.07, 1.0, 3.0, "A", "Loose or corroded terminal", "Check and tighten terminals"),
}


def forecast(values, name, window=45, horizon=365):
    """Return None if there is no rising trend, otherwise a prediction."""
    healthy, noise, limit, failure = CHECKS[name][:4]
    y = np.array(values[-window:], dtype=float)
    if len(y) < 14:
        return None
    now = np.median(y[-3:])
    if now - healthy < 4 * noise:  # still within normal scatter
        return None
    x = np.arange(len(y))
    future = np.arange(len(y), len(y) + horizon)

    # Fit  value = a + b * exp(k * day)  for many growth speeds k.
    # A tiny k is a straight line, a bigger k is a fault that is speeding up.
    fits = []
    for k in np.linspace(0.001, 0.06, 60):
        shape = np.column_stack([np.ones(len(y)), np.exp(k * x)])
        a, b = np.linalg.lstsq(shape, y, rcond=None)[0]
        if b > 0:
            error = np.sum((shape @ [a, b] - y) ** 2)
            fits.append((error, k, a, b))
    if not fits:
        return None
    best = min(fits)
    error, k, a, b = best
    rise = b * (np.exp(k * x[-1]) - 1)
    if rise < 3 * noise:  # not really rising
        return None

    # Every curve that fits nearly as well gives a possible failure day
    possible = []
    for e, k2, a2, b2 in fits:
        if e <= error * 1.1:
            crossed = np.nonzero(a2 + b2 * np.exp(k2 * future) >= failure)[0]
            possible.append(int(crossed[0]) + 1 if len(crossed) else horizon + 1)
    earliest, latest = min(possible), max(possible)
    if now >= failure:
        earliest = latest = 0

    if earliest > horizon:
        days = plan_in = None
    else:
        days = earliest
        # keep a safety margin, and act at once if already past the limit
        plan_in = min(3, days) if now >= limit else int(days * 0.7)
    projected = a + b * np.exp(k * future)
    over = np.nonzero(projected >= failure)[0]
    end = int(over[0]) + 1 if len(over) else 90
    return {
        "now": now,
        "per_week": b * (np.exp(k * x[-1]) - np.exp(k * x[-8])),
        "days": days,
        "latest": None if latest > horizon else latest,
        "plan_by": None if plan_in is None else date.today() + timedelta(days=plan_in),
        "projected": projected[: min(end, horizon)],
    }
