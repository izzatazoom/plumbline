"""The "noise area" rule (Zarattini, Aziz and Barbon, 2024), as published. The past test and the live practice account both use this file.

Every 30 minutes in New York stock hours: buy when price is above the day's normal range and the day's average price, sell when it is below both.
Leave when price falls back inside, or at the end of the day. Normal range = the average move from the open at that time of day over 14 days.
It informs the practice account only. It is unproven, and it never touches Plumbline's own signals.
"""
import numpy as np
from .config import GOLD, NAS, SLIPPAGE
from .timeutil import NY, to_wall

HOURS = {GOLD: (500, 810), NAS: (570, 960)}


def days(m, hours=HOURS[NAS], live=False):
    """One row per day, one column per minute. A missing minute repeats the last price. live: keep the newest day although it is not finished."""
    w = to_wall(m["t"], NY)
    a, b = hours
    mi, d = (w % 86400) // 60, w // 86400
    k = np.flatnonzero((mi >= a) & (mi < b) & ((d + 3) % 7 < 5))
    ud, i = np.unique(d[k], return_inverse=True)
    x = {q: np.full((len(ud), b - a), np.nan) for q in "ohlcv"}
    x["sp"] = np.full((len(ud), b - a), np.nan)
    for q in x:
        x[q][i, mi[k] - a] = m[q][k]
    t0 = np.zeros(len(ud), np.int64); t0[i[::-1]] = m["t"][k][::-1]
    last = np.where(np.isfinite(x["c"]), np.arange(b - a), -1).max(1)
    ok = np.isfinite(x["o"][:, 0]) & ((np.isfinite(x["c"]).mean(1) > 0.4) | (live & (np.arange(len(ud)) == len(ud) - 1)))
    x = {q: v[ok] for q, v in x.items()}
    last, t0 = last[ok], t0[ok]
    fill = np.maximum.accumulate(np.where(np.isfinite(x["c"]), np.arange(b - a), 0), 1)
    c = np.take_along_axis(x["c"], fill, 1)
    for q in "ohl":
        x[q] = np.where(np.isfinite(x[q]), x[q], c)
    x["c"], x["v"] = c, np.nan_to_num(x["v"])
    x["sp"] = np.where(np.isfinite(x["sp"]), x["sp"], np.nanmedian(x["sp"]))
    return x, last, t0


def noise(x, i, last, prev, sig):
    """[(direction, enter minute, leave minute, stop price or None)]"""
    o, c = x["o"][i], x["c"][i]
    if not np.isfinite(sig[i]).all():
        return []
    up, dn = max(o[0], prev) * (1 + sig[i]), min(o[0], prev) * (1 - sig[i])
    vol = np.cumsum(x["v"][i])
    avg = np.cumsum((x["h"][i] + x["l"][i] + c) / 3 * x["v"][i]) / np.maximum(vol, 1e-9)
    out, pos, at = [], 0, 0
    for k in range(29, last, 30):
        p = c[k]
        if pos and (p < max(up[k], avg[k]) if pos > 0 else p > min(dn[k], avg[k])):
            out.append((pos, at, k + 1)); pos = 0
        if not pos:
            pos = 1 if p > up[k] and p > avg[k] else -1 if p < dn[k] and p < avg[k] else 0
            at = k + 1
    if pos:
        out.append((pos, at, None))
    return out


def normal(x):
    """The average move from the open at each minute, from the 14 days before. Never today."""
    move = np.abs(x["c"] / x["o"][:, :1] - 1)
    cs = np.vstack([np.zeros(move.shape[1]), np.cumsum(move, 0)])
    out = np.full(move.shape, np.nan)
    out[14:] = (cs[14:-1] - cs[:-15]) / 14
    return out


def slippage(sym, x):
    """Per side, in price units. Indexes share one relative size; gold scales with its price."""
    o = x["o"][:, 0]
    return SLIPPAGE[GOLD] * o / np.nanmedian(x["c"][-20:]) if sym == GOLD else SLIPPAGE[NAS] / 29500 * o


def fills(x, i, last, g, a, b=None, px=None):
    """Price in and out: buy at the ask, sell at the bid. b None means the end of the day."""
    j = last if b is None else min(b, last)
    e = x["o"][i, a] + (x["sp"][i, a] if g > 0 else 0)
    q = px if px is not None else x["c"][i, j] if b is None or b > last else x["o"][i, b]
    return e, q + (x["sp"][i, j] if g < 0 else 0)


def today(sym, m, day, over):
    """The rule's trades on one New York day, from the minutes known so far. over: the day has ended.

    [dict(t, dir, entry, unit, exit, exit_t, ret)]. exit is None while the trade is open. unit = a normal full-day move in price units.
    """
    x, last, t0 = days(m, HOURS[sym], live=True)
    i = np.flatnonzero(to_wall(t0, NY) // 86400 == day)
    if not len(i) or i[0] < 14:
        return []
    i = int(i[0])
    sig, slip = normal(x), slippage(sym, x)[i]
    out = []
    for g, a, b in noise(x, i, last[i], x["c"][i - 1, last[i - 1]], sig):
        done = b is not None or over
        e, q = fills(x, i, last[i], g, a, b)
        out.append(dict(t=int(t0[i] + 60 * a), dir=g, entry=float(e), unit=float(sig[i][-1] * x["o"][i, 0]), exit=float(q) if done else None,
                        exit_t=int(t0[i] + 60 * (b if b is not None else last[i] + 1)) if done else None, gain=float((q - e) * g - 2 * slip) if done else None))
    return out
