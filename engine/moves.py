"""Sudden price moves, measured on closed one-minute candles only. This informs; it never makes or changes a signal."""
import numpy as np

SPAN = 15 * 60            # look at the last 15 minutes
BACK = 20 * 86400         # "normal" is the typical 15-minute move of the last 20 days
QUIET = 60 * 60           # at most one alert an hour for each market...
AGAIN = 1.5               # ...unless the move grows by half or turns round
TIMES = {"XAUUSD": 12.0, "NAS100": 12.0}   # about 3 a week on gold and 4 on Nasdaq over the past year


def changes(m1):
    """For each minute: the change over the 15 minutes that ended at its close. NaN across breaks and weekends."""
    t, c = m1["tc"], m1["c"]
    j = np.searchsorted(t, t - SPAN, side="right") - 1
    ok = (j >= 0) & (t - t[np.maximum(j, 0)] <= SPAN + 300)
    return np.where(ok, c - c[np.maximum(j, 0)], np.nan)


def normal(m1, ch, end):
    """Typical size of a 15-minute move over the 20 days before `end`."""
    a, b = np.searchsorted(m1["tc"], [end - BACK, end - SPAN], side="right")
    x = np.abs(ch[a:b])
    x = x[np.isfinite(x)]
    return float(np.median(x)) if len(x) > 2000 else np.nan


def check(sym, m1, last=None):
    """Is the newest closed minute the end of a sudden move? `last` is the previous alert for this market."""
    if len(m1["tc"]) < 2000:
        return None
    ch, end = changes(m1), int(m1["tc"][-1])
    n, x = normal(m1, ch, end), float(ch[-1])
    if not np.isfinite(x) or not np.isfinite(n) or n <= 0 or abs(x) < TIMES[sym] * n:
        return None
    if last and end - last["t"] < QUIET and x * last["change"] > 0 and abs(x) < AGAIN * abs(last["change"]):
        return None
    price = float(m1["c"][-1])
    return dict(symbol=sym, t=end, change=x, pct=100 * x / (price - x), times=abs(x) / n, price=price)
