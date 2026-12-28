import math
from statistics import NormalDist
import numpy as np

N = NormalDist()


def summary(r):
    r = np.asarray(r, float)
    n = len(r)
    if n == 0:
        return dict(n=0)
    w, l = r[r > 0.05], r[r < -0.05]
    eq = np.cumsum(r)
    dd = np.maximum.accumulate(np.r_[0, eq])[1:] - eq
    gp, gl = r[r > 0].sum(), -r[r < 0].sum()
    return dict(n=n, win_rate=round(len(w) / n, 4), avg=round(float(r.mean()), 4), total=round(float(r.sum()), 2),
                avg_win=round(float(w.mean()), 3) if len(w) else None, avg_loss=round(float(l.mean()), 3) if len(l) else None,
                pf=round(float(gp / gl), 3) if gl > 0 else None, max_dd=round(float(max(dd.max(), 0)), 2),
                streak=streak(r), t=round(tstat(r), 2))


def tstat(r):
    r = np.asarray(r, float)
    return float(r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))) if len(r) > 2 and r.std() > 0 else 0.0


def streak(r):
    b = k = 0
    for x in r:
        k = k + 1 if x < -0.05 else 0
        b = max(b, k)
    return b


def boot_weeks(r, t, runs=4000, seed=7):
    """Resample whole weeks so trades that cluster together stay together."""
    r, wk = np.asarray(r, float), np.asarray(t) // (7 * 86400)
    if len(r) < 5:
        return [None, None]
    u, inv = np.unique(wk, return_inverse=True)
    s, c = np.bincount(inv, weights=r), np.bincount(inv)
    k = np.random.default_rng(seed).integers(0, len(u), (runs, len(u)))
    m = s[k].sum(1) / c[k].sum(1)
    return [round(float(x), 4) for x in np.percentile(m, [5, 95])]


def deflated_sharpe(r, trial_sharpes):
    """Bailey & Lopez de Prado (2014): chance the edge is real after allowing for how many versions were tried."""
    r = np.asarray(r, float)
    n, T = len(trial_sharpes), len(r)
    if T < 10 or n < 2 or r.std() == 0:
        return 0.0
    sr = r.mean() / r.std(ddof=1)
    g = 0.5772156649
    sd = float(np.std(trial_sharpes, ddof=1))
    sr0 = sd * ((1 - g) * N.inv_cdf(1 - 1 / n) + g * N.inv_cdf(1 - 1 / (n * math.e)))
    z = (r - r.mean()) / r.std()
    sk, ku = float((z ** 3).mean()), float((z ** 4).mean())
    den = math.sqrt(max(1e-9, 1 - sk * sr + (ku - 1) / 4 * sr * sr))
    return round(N.cdf((sr - sr0) * math.sqrt(T - 1) / den), 4)


def shuffle_risk(r, runs=5000, seed=11):
    """Same trades in random orders: how bad could the drawdown and losing streak realistically get?"""
    r = np.asarray(r, float)
    if len(r) < 5:
        return {}
    rng = np.random.default_rng(seed)
    dd, st = np.empty(runs), np.empty(runs)
    for i in range(runs):
        x = rng.permutation(r)
        e = np.cumsum(x)
        dd[i] = (np.maximum.accumulate(np.maximum(e, 0)) - e).max()
        z = np.flatnonzero(np.r_[True, x >= -0.05, True])
        st[i] = np.diff(z).max() - 1
    q = lambda a, p: round(float(np.percentile(a, p)), 1)
    return dict(dd_typical=q(dd, 50), dd_bad=q(dd, 95), streak_typical=int(q(st, 50)), streak_bad=int(q(st, 95)))


def trades_needed(r, power_z=1.645 + 0.842):
    """Trades needed to tell this average apart from zero (95% confidence, 80% power)."""
    r = np.asarray(r, float)
    if len(r) < 10 or r.mean() <= 0:
        return None
    return int(math.ceil((power_z * r.std(ddof=1) / r.mean()) ** 2))
