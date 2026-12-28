"""What happens to a trade after the signal. Used by the backtest and by live tracking.

Bid candles are given; the ask is bid + spread. Buys fill at the ask and exit at the bid, sells the reverse.
Stop and target in the same minute counts as a loss. This module only measures; it cannot place trades.
"""
from dataclasses import dataclass
import math
import numpy as np
from numba import njit

LATE_R = 0.3            # "Too late, skip" once price has moved this far (in R) past the entry
DELAY = 60              # one minute to read the alert and tap in MT5
STATUS = {0: "open", 1: "loss", 2: "breakeven", 3: "win", 4: "expired", 5: "closed"}
OPEN, LOSS, BE, WIN, EXPIRED, TIMED = range(6)


@dataclass
class Cost:
    default_spread: float
    slip: float                   # per side, price units
    commission: float = 0.0       # round trip, price units
    spread_mult: float = 1.0
    delay: int = DELAY

    def worse(self):
        return Cost(self.default_spread, self.slip * 2, self.commission, self.spread_mult * 1.5, self.delay)


@njit(cache=True)
def _walk(t, tc, o, h, l, c, sp, ts, close, d, dist, flat, dsp, mult, slip, comm, delay, two, r1, r2, late):
    m = len(ts)
    R, S, X, T1 = np.full(m, np.nan), np.zeros(m, np.int64), np.zeros(m, np.int64), np.zeros(m, np.int64)
    E = np.full(m, np.nan)
    F = np.full(m, np.nan)
    SL = np.full(m, np.nan)
    P1 = np.full(m, np.nan)
    P2 = np.full(m, np.nan)
    RK = np.full(m, np.nan)
    LIM = np.full(m, np.nan)
    MF = np.full(m, np.nan)
    n = len(t)
    for q in range(m):
        j = np.searchsorted(tc, ts[q], side="right") - 1        # minute that ended at the signal time
        s0 = sp[j] if j >= 0 and not np.isnan(sp[j]) else dsp
        s0 *= mult
        g = d[q]
        entry = close[q] + s0 if g > 0 else close[q]
        stop = close[q] - dist[q] if g > 0 else close[q] + dist[q] + s0
        risk = abs(entry - stop)
        E[q], SL[q], RK[q] = entry, stop, risk
        P1[q], P2[q] = entry + g * r1 * risk, entry + g * r2 * risk
        LIM[q] = entry + g * late * risk
        if j + 1 >= n:
            continue
        k = np.searchsorted(t, ts[q] + delay)
        if k >= n:
            continue
        if t[k] - ts[q] > 900 or t[k] >= flat[q]:
            S[q], X[q], R[q] = 4, ts[q], 0.0
            continue
        s = (sp[k] if not np.isnan(sp[k]) else dsp) * mult
        px = o[k] + s if g > 0 else o[k]
        # skip when price ran away, or already hit the stop before entry
        dead = (px - LIM[q]) * g > 0
        for z in range(j + 1, k):
            if (g > 0 and l[z] <= stop) or (g < 0 and h[z] + s >= stop):
                dead = True
        if (px - stop) * g <= 0:
            dead = True
        if dead:
            S[q], X[q], R[q] = 4, t[k], 0.0
            continue
        fill = px + g * slip
        F[q] = fill
        part, bank, sl, best = 1.0, 0.0, stop, 0.0
        half = False
        for z in range(k, n):
            s = (sp[z] if not np.isnan(sp[z]) else dsp) * mult
            ad = 0.0 if g > 0 else s                       # exits: buys on the bid, sells on the ask
            if t[z] >= flat[q] or (z > k and t[z] - t[z - 1] > 4 * 3600):
                ex = o[z] + ad if t[z] - flat[q] < 1800 and z > k and t[z] - t[z - 1] <= 1800 else c[max(z - 1, k)] + ad
                bank += part * ((ex - g * slip) - fill) * g
                S[q], X[q] = 5, min(t[z], flat[q])
                part = 0.0
                break
            hi, lo, op = h[z] + ad, l[z] + ad, o[z] + ad
            best = max(best, ((hi if g > 0 else lo) - fill) * g)
            hit = lo <= sl if g > 0 else hi >= sl
            if hit:
                px = min(sl, op) if g > 0 else max(sl, op)
                bank += part * ((px - g * slip) - fill) * g
                S[q], X[q], part = (2 if half else 1), t[z], 0.0
                break
            tgt2 = hi >= P2[q] if g > 0 else lo <= P2[q]
            if two and not half:
                if (hi >= P1[q] if g > 0 else lo <= P1[q]):
                    bank += 0.5 * (P1[q] - fill) * g
                    part, half, sl, T1[q] = 0.5, True, fill, t[z]
                    if (c[z] + ad - sl) * g <= 0:          # fell straight back to entry inside the same minute
                        bank += part * (-slip)
                        S[q], X[q], part = 2, t[z], 0.0
                        break
                continue
            if tgt2:
                bank += part * (P2[q] - fill) * g
                S[q], X[q], part = 3, t[z], 0.0
                break
        if part > 0:
            S[q] = 0
            bank += part * ((c[n - 1] + (0.0 if g > 0 else s)) - fill) * g
        R[q] = (bank - comm) / risk
        MF[q] = best / risk
    return R, S, X, T1, E, F, SL, P1, P2, RK, LIM, MF


def outcomes(m1, ts, close, d, dist, flat, cost, plan="two", t2=3.0):
    two = plan == "two"
    r2 = t2 if two else 2.0
    x = _walk(m1["t"], m1["tc"], m1["o"], m1["h"], m1["l"], m1["c"], m1["sp"], np.asarray(ts, np.int64),
              np.asarray(close, float), np.asarray(d, np.int64), np.asarray(dist, float), np.asarray(flat, np.int64),
              cost.default_spread, cost.spread_mult, cost.slip, cost.commission, cost.delay, two, 1.0, r2, LATE_R)
    return dict(zip(("r", "status", "exit_t", "t1_t", "plan_entry", "fill", "stop", "t1", "t2", "risk", "limit", "mfe"), x))


@njit(cache=True)
def one_at_a_time(ts, day, exit_t, status):
    keep, busy, cur = np.zeros(len(ts), np.bool_), 0, -1
    for i in range(len(ts)):
        if day[i] != cur:
            cur, busy = day[i], 0
        if ts[i] >= busy:
            keep[i] = True
            busy = exit_t[i] if status[i] != 0 else 2**62
    return keep


# ---------------------------------------------------------------- position size

def size(entry, stop, spec, balance=100.0, risk_pct=1.0):
    """Lot size rounded down to the broker's step. Never raises risk to make a trade fit."""
    per_lot = abs(entry - stop) / spec["tick_size"] * spec["tick_value"] + spec.get("commission_per_lot", 0.0)
    budget = balance * risk_pct / 100.0
    step, mn = spec["lot_step"], spec["min_lot"]
    raw = budget / per_lot if per_lot > 0 else 0.0
    lots = math.floor(raw / step + 1e-9) * step
    fits = lots >= mn - 1e-12
    use = lots if fits else mn
    dec = max(0, -int(math.floor(math.log10(step) + 1e-9)))
    return dict(lots=round(use, dec), fits=bool(fits), risk_usd=round(use * per_lot, 2),
                risk_pct=round(100 * use * per_lot / balance, 2), can_split=bool(use >= 2 * mn - 1e-12),
                half_lots=round(math.floor(use / 2 / step + 1e-9) * step, dec) if use >= 2 * mn - 1e-12 else None,
                need_balance=round(mn * per_lot * 100 / risk_pct, 0), need_balance_split=round(2 * mn * per_lot * 100 / risk_pct, 0),
                verified=bool(spec.get("verified")))
