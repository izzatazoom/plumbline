"""Does the panel's majority help? Run: python -m engine.backtest.panel_test   Writes reports/panel_<market>.json

Fixed before running: (1) follow every new majority as a day trade: stop 1.5 ATR, target 2R, closed by the end of the day, all costs;
(2) compare the next day's price change after each tally with an average day, because both markets mostly rose.
"""
import json, sys, time
import numpy as np
from .. import panel as N, pipeline as P, sessions as S, trade as TR
from ..config import MARKETS, REPORTS
from ..data import related, store
from . import stats
from .run import STUDY_START, WARM, base_cost, lock_time


def after(tc, c, secs):
    k = np.searchsorted(tc, tc + secs, side="left")
    ok = k < len(tc)
    return np.where(ok, 100 * (c[np.minimum(k, len(tc) - 1)] / c - 1), np.nan)


def edge(x, base, t):
    """Average minus the average day, with a range from resampling whole weeks."""
    ok = np.isfinite(x)
    lo, hi = stats.boot_weeks(x[ok] - base[ok], t[ok], runs=2000)
    return dict(n=int(ok.sum()), avg=float(x[ok].mean()) if ok.any() else None, extra=float((x[ok] - base[ok]).mean()) if ok.any() else None, lo=lo, hi=hi)


def run(sym, src="mt5"):
    m1 = store.load_m1(sym, src)
    since = max(STUDY_START, int(m1["t"][0]) + WARM)
    rel = related.load(sym, src)
    f = P.features(sym, N.TF, store.load_m1(sym, src, start=since - WARM), rel)
    names, v = N.votes(sym, f, store.resample(m1, "D1"), store.resample(m1, "MN"))
    q, tc = N.count(v), f["tc"]
    use = tc >= since
    lock = lock_time(sym, src)[1]
    ev = np.flatnonzero(N.starts(tc, q["way"]) & use)
    o = TR.outcomes(m1, tc[ev], f["c"][ev], q["way"][ev], 1.5 * f["atr"][ev], S.flat_time(tc[ev]), base_cost(sym, m1, src), "one", 2.0)
    done = ~np.isin(o["status"], (TR.OPEN, TR.EXPIRED))
    r, t, d = o["r"][done], tc[ev][done], q["way"][ev][done]
    part = lambda k: {**stats.summary(r[k]), "range": stats.boot_weeks(r[k], t[k])}
    say = np.maximum(q["buy"] + q["sell"], 1)
    share = q["buy"] / say
    out = dict(symbol=sym, source=src, at=time.strftime("%Y-%m-%d %H:%M"), since=int(since), until=int(tc[-1]), lock=int(lock), strategies=len(names),
               trades=dict(all=part(t > 0), buy=part(d > 0), sell=part(d < 0), older=part(t < lock), newer=part(t >= lock)),
               per_week=round(len(ev) / ((tc[-1] - since) / (7 * 86400)), 2), time_in=dict(buy=float((q["way"][use] > 0).mean()), sell=float((q["way"][use] < 0).mean())))
    for nm, secs in (("day", 86400), ("week", 7 * 86400)):
        x = after(tc, f["c"], secs)
        base = np.full(len(tc), np.nanmean(x[use]))
        g = {"Majority buy": q["way"] > 0, "No majority": q["way"] == 0, "Majority sell": q["way"] < 0}
        out[nm] = dict(average=float(base[0]), groups=[dict(name=k, **edge(x[z & use], base[z & use], tc[z & use])) for k, z in g.items() if (z & use).any()])
    k = np.flatnonzero(np.r_[True, np.diff(q["way"]) != 0] & use | (np.arange(len(tc)) == np.argmax(use)))
    (REPORTS / f"panel_ways_{sym}.json").write_text(json.dumps([tc[k].tolist(), q["way"][k].tolist()]))      # when the majority changed
    (REPORTS / f"panel_{sym}.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    for s in sys.argv[1:] or MARKETS:
        x = run(s)
        print(s, "since", time.strftime("%Y-%m-%d", time.gmtime(x["since"])), "per week", x["per_week"], "time in", x["time_in"])
        for k, z in x["trades"].items(): print("  ", k, {q: z.get(q) for q in ("n", "win_rate", "avg", "t", "range")})
        for k in ("day", "week"):
            print("  ", k, "average", round(x[k]["average"], 3)); [print("     ", {a: (round(b, 3) if isinstance(b, float) else b) for a, b in g.items()}) for g in x[k]["groups"]]
