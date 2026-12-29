"""Published day-trading rules, tested as they were published. Run: python -m engine.backtest.ideas   Writes reports/ideas.json

Fixed on 28 December 2026 before the first run. No setting was tuned here, and all costs are included.
1. Noise area (Zarattini, Aziz and Barbon, 2024). Every 30 minutes: buy above the day's normal range, sell below it. Leave when price falls back
   inside the band or through the day's average price. Range = the average move from the open at that time of day over 14 days.
2. Opening candle (Zarattini and Aziz, 2023). Follow the first 5-minute candle. Stop at its other end, target 10 times the risk, or close at day end.
3. Last half hour (Gao, Han, Li and Zhou, 2018). Trade the last 30 minutes in the direction of the first 30, measured from yesterday's close.
Stock indexes use New York stock hours. Gold uses 08:20 to 13:30 New York and skips rule 3, which was published for stocks.
The fair test is the part after 1 June 2024: the papers' authors could not have seen it. An idea is worth more work only if, in that part, Nasdaq AND
US500 are both above zero (gold: gold itself) and the low end of the weekly range is above zero on the whole history.
Results are in hundredths of a percent of the price (bp), because rules 1 and 3 have no fixed stop.
"""
import json, sys, time
import numpy as np
from ..config import GOLD, NAS, REPORTS, SLIPPAGE, CONTRACT
from ..data import store
from ..noise import HOURS, days, fills, normal, noise, slippage
from . import stats

SINCE, FRESH = (int(np.datetime64(d, "s").astype(np.int64)) for d in ("2015-01-01", "2024-06-01"))
NAMES = {"noise": "Noise area", "opening": "Opening candle", "last": "Last half hour"}


def run(sym):
    x, last, t0 = days(store.load_m1(sym, "mt5", start=SINCE), HOURS.get(sym, (570, 960)))
    n, w = x["c"].shape
    com = CONTRACT[GOLD]["commission_per_lot"] / CONTRACT[GOLD]["contract_size"] if sym == GOLD else 0.0
    slip, sig = slippage(sym, x), normal(x)
    out = {k: [] for k in (("noise", "opening") if sym == GOLD else NAMES)}

    def book(k, i, g, a, b=None, px=None):
        """Buy at the ask, sell at the bid, slip both ways."""
        e, q = fills(x, i, last[i], g, a, b, px)
        out[k].append((int(t0[i]), g, 1e4 * ((q - e) * g - 2 * slip[i] - com) / e))

    for i in range(1, n):
        prev = x["c"][i - 1, last[i - 1]]
        for g, a, b in noise(x, i, last[i], prev, sig):
            if a <= last[i]:
                book("noise", i, g, a, b)
        g = int(np.sign(x["c"][i, 4] - x["o"][i, 0]))
        if g and last[i] > 60:
            e, st = x["o"][i, 5], x["l"][i, :5].min() if g > 0 else x["h"][i, :5].max()
            sp = x["sp"][i, 5:last[i] + 1] if g < 0 else 0.0                         # a sell is closed at the ask
            hit = np.flatnonzero(x["l"][i, 5:last[i] + 1] <= st if g > 0 else x["h"][i, 5:last[i] + 1] + sp >= st)
            tg = e + g * 10 * abs(e - st)
            win = np.flatnonzero(x["h"][i, 5:last[i] + 1] >= tg if g > 0 else x["l"][i, 5:last[i] + 1] + sp <= tg)
            h, z = hit[0] if len(hit) else 9999, win[0] if len(win) else 9999
            if (e - st) * g > 0:
                if h <= z and h < 9999:                                             # same minute counts as the stop
                    op = x["o"][i, 5 + h]
                    book("opening", i, g, 5, 5 + h, min(st, op) if g > 0 else max(st - x["sp"][i, 5 + h], op))
                elif z < 9999:
                    book("opening", i, g, 5, 5 + z, tg if g > 0 else tg - x["sp"][i, 5 + z])
                else:
                    book("opening", i, g, 5)
        if "last" in out and last[i] >= w - 5:
            g = int(np.sign(x["c"][i, 29] / prev - 1))
            if g:
                book("last", i, g, w - 30)
    res = {}
    for k, z in out.items():
        t, d, r = (np.array(q) for q in zip(*z))
        def part(m):
            return dict(n=int(m.sum()), avg=round(float(r[m].mean()), 2), won=round(float((r[m] > 0).mean()), 3), t=round(stats.tstat(r[m]), 2), range=stats.boot_weeks(r[m], t[m]))
        yr = t.astype("datetime64[s]").astype("datetime64[Y]").astype(int) + 1970
        res[k] = dict(all=part(t > 0), before=part(t < FRESH), fresh=part(t >= FRESH), buy=part(d > 0), sell=part(d < 0), years={int(y): round(float(r[yr == y].sum()) / 100, 1) for y in np.unique(yr)})
    return sym, dict(first=int(t0[0]), last=int(t0[-1]), days=n, rules=res)


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(3) as ex:
        o = dict(ex.map(run, (NAS, "US500", GOLD)))
    ok = {}
    for k in NAMES:
        z = {s: o[s]["rules"][k] for s in o if k in o[s]["rules"]}
        ok[f"{k}-indexes"] = all(z[s]["fresh"]["avg"] > 0 and z[s]["all"]["range"][0] > 0 for s in (NAS, "US500"))
        if GOLD in z:
            ok[f"{k}-gold"] = z[GOLD]["fresh"]["avg"] > 0 and z[GOLD]["all"]["range"][0] > 0
        for s in z:
            print(NAMES[k], s, *(f"\n   {q:7}{z[s][q]}" for q in ("all", "before", "fresh", "buy", "sell", "years")))
    print("worth more work:", ok)
    (REPORTS / "ideas.json").write_text(json.dumps(dict(at=time.strftime("%Y-%m-%d %H:%M"), markets=o, worth=ok), indent=1))
