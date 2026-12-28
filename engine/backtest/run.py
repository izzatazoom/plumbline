"""One command: python -m engine.backtest   (add --source mt5 to use Pepperstone prices)

Tuning sees only the first 80% of the study period. The locked 20% is opened once per frozen strategy.
"""
import argparse, itertools, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from .. import news, pipeline as P, sessions as S, trade as TR
from ..config import CONTRACT, ENTRY_TFS, GOLD, MARKETS, NAS, REPORTS, ROOT, SLIPPAGE
from ..data import related, store
from . import rules, stats

STUDY_START = int(np.datetime64("2014-01-01", "s").astype(np.int64))
WARM = 550 * 86400
FLOORS = (1.0, 1.5, 2.0)
PLANS = (("two", 3.0), ("two", 4.0), ("one", 2.0))
CONFIRMS = ("either", "both")
LEDGER = REPORTS / "locked_test_ledger.json"
PRESETS = ROOT / "engine" / "presets"
YEAR = 365.25 * 86400


def base_cost(symbol, m1, source):
    sp = m1["sp"][-600000:]
    med = float(np.nanmedian(sp)) if np.isfinite(sp).any() else {GOLD: 0.35, NAS: 3.5}[symbol]
    # HistData's measured gold spread is already wider than Pepperstone Razor's spread plus commission,
    # so commission is added only when the prices come from MT5.
    com = CONTRACT[symbol]["commission_per_lot"] / CONTRACT[symbol]["contract_size"] if source == "mt5" else 0.0
    return TR.Cost(med, SLIPPAGE[symbol], com)


def cheap_cost(symbol):
    """What a low-cost broker account might charge. Shown for comparison only; never used for the verdict."""
    return {GOLD: TR.Cost(0.15, 0.03, 0.07), NAS: TR.Cost(1.2, 0.5, 0.0)}[symbol]


def lock_time(symbol, source):
    m = store.load_m1(symbol, source, start=STUDY_START)
    a, b = max(STUDY_START, int(m["t"][0]) + WARM if source == "mt5" else STUDY_START), int(m["tc"][-1])
    k = a + (1 - rules.LOCK_SHARE) * (b - a)
    return a, int(k // (7 * 86400) * (7 * 86400) + 3 * 86400), b      # a Sunday 00:00 UTC, so no trade straddles it


class Lab:
    """Pre-computes the result of a trade at every tradeable candle, so any vote rule can be scored instantly."""

    def __init__(self, symbol, tf, source, end):
        self.symbol, self.tf = symbol, tf
        self.start, _, _ = lock_time(symbol, source)
        self.m1 = store.load_m1(symbol, source, start=self.start - WARM, end=end)
        assert self.m1["tc"][-1] <= end
        self.f = P.features(symbol, tf, self.m1, related.load(symbol, source, self.start - WARM, end))
        self.ev = news.times()
        self.cost = base_cost(symbol, self.m1, source)
        f = self.f
        self.tc, self.big = f["tc"], f["big"]
        self.time_ok = S.can_enter(f["tc"]) & ~news.paused(f["tc"], self.ev, 30) & (f["tc"] >= self.start) & np.isfinite(f["calm"])
        self.open = self.time_ok & (self.big != 0)
        self.flat = S.flat_time(f["t"])
        self.sess = f["session_close"]
        self.cache = {}

    def res(self, floor=1.5, plan="two", t2=3.0, cost=None, direction=None, tag=""):
        key = (floor, plan, t2, tag)
        if key not in self.cache:
            d = self.big if direction is None else direction
            f, i = self.f, np.flatnonzero(self.time_ok & (d != 0))
            dist = P.stop_distance(f, d, floor)
            o = TR.outcomes(self.m1, f["tc"][i], f["c"][i], d[i], dist[i], self.flat[i], cost or self.cost, plan, t2)
            r = np.full(f["n"], np.nan)
            r[i] = np.where(o["status"] == TR.EXPIRED, np.nan, o["r"])
            x = np.zeros(f["n"], np.int64)
            x[i] = o["exit_t"]
            s = np.zeros(f["n"], np.int64)
            s[i] = o["status"]
            self.cache[key] = (r, x, s)
        return self.cache[key]

    def take(self, fire, res, lo, hi):
        """Apply one-trade-at-a-time and return the candle indexes actually traded in [lo, hi)."""
        r, x, s = res
        i = np.flatnonzero(fire & (self.tc >= lo) & (self.tc < hi))
        if len(i) == 0:
            return i
        k = TR.one_at_a_time(self.tc[i], self.f["day"][i].astype(np.int64), x[i], s[i])
        i = i[k]
        return i[np.isfinite(r[i])]

    def fresh_vote(self, v, d=None):
        d = self.big if d is None else d
        on = (v == d) & (d != 0)
        return on & ~np.r_[False, on[:-1]]

    # ---- choosing settings, on training data only
    def method_table(self, lo, hi):
        res = self.res()
        r = res[0]
        base = r[self.open & (self.tc >= lo) & (self.tc < hi)]
        base = float(np.nanmean(base))
        mid, out = (lo + hi) / 2, []
        for m in P.MARKET_METHODS[self.symbol]:
            i = self.take(self.fresh_vote(self.f["votes"][m]) & self.open, res, lo, hi)
            x = r[i] - base
            h1, h2 = x[self.tc[i] < mid], x[self.tc[i] >= mid]
            ok = len(x) >= 60 and len(h1) > 20 and len(h2) > 20
            out.append(dict(method=m, group=P.METHODS[m][0], n=len(x), avg=float(r[i].mean()) if len(i) else 0.0,
                            edge=float(x.mean()) if len(x) else 0.0, t=stats.tstat(x) if len(x) > 3 else 0.0,
                            keep=bool(ok and h1.mean() > 0 and h2.mean() > 0 and stats.tstat(x) > 1.0)))
        return out, base

    def fit(self, lo, hi, log=None):
        tab, base = self.method_table(lo, hi)
        meth, counted, rank = {}, [], []
        for g in P.GROUPS:
            c = sorted([m for m in tab if m["group"] == g], key=lambda m: -m["t"])
            k = [m["method"] for m in c if m["keep"]][:2]
            rank.append((c[0]["t"], g))
            meth[g] = k or [c[0]["method"]]
            if k:
                counted.append(g)
        forced = []
        for _, g in sorted(rank, reverse=True):           # a grade needs three groups to exist at all
            if len(counted) >= 3:
                break
            if g not in counted:
                counted.append(g)
                forced.append(g)
        while True:
            counted = [g for g in P.GROUPS if g in counted]
            score = {}
            for fl, (pl, t2), cf in itertools.product(FLOORS, PLANS, CONFIRMS):
                p = P.Preset(self.symbol, self.tf, dict(meth), counted, stop_floor=fl, plan=pl, t2=t2, confirm=cf)
                i, r = self.trades(p, lo, hi)
                score[fl, (pl, t2), cf] = (stats.tstat(r) if len(r) >= 60 else -9.0, len(r), float(r.mean()) if len(r) else 0.0)
                if log is not None:
                    log.append(float(r.mean() / r.std()) if len(r) > 20 and r.std() > 0 else 0.0)
            # Groups that almost never agree give too few trades to judge. Then add the next-ranked group.
            # This looks only at the number of training trades, never at profit.
            rest = [g for _, g in sorted(rank, reverse=True) if g not in counted]
            if max(s[1] for s in score.values()) >= 60 or not rest:
                break
            counted.append(rest[0])
            forced.append(rest[0])
        def smooth(k):                                     # prefer a wide good area to one sharp peak
            fl, pl, cf = k
            j = FLOORS.index(fl)
            near = [score[FLOORS[q], pl, cf][0] for q in range(max(0, j - 1), min(3, j + 2))]
            return 0.5 * score[k][0] + 0.5 * float(np.mean(near))
        fl, (pl, t2), cf = max(score, key=smooth)
        return P.Preset(self.symbol, self.tf, meth, counted, stop_floor=fl, plan=pl, t2=t2, confirm=cf), tab, forced

    def fires(self, p, direction=None):
        return P.decide(self.f, p, self.ev, direction)

    def trades(self, p, lo, hi, fire=None):
        res = self.res(p.stop_floor, p.plan, p.t2)
        dec = self.fires(p)
        i = self.take((dec["fire"] if fire is None else fire) & self.time_ok, res, lo, hi)
        self.last = dec
        return i, res[0][i]


def folds(a, lock):
    """Expanding training window, then the next unseen year."""
    out, t = [], a + 4 * YEAR
    while t < lock - 0.25 * YEAR:
        e = min(t + YEAR, lock)
        if lock - e < 0.25 * YEAR:
            e = lock
        out.append((int(a), int(t), int(e)))
        t = e
    return out


def tune_one(arg):
    """All tuning work for one market and one entry timeframe. Never sees locked data."""
    symbol, tf, source = arg
    a, lock, _ = lock_time(symbol, source)
    lab = Lab(symbol, tf, source, lock)
    trials, out = [], dict(symbol=symbol, tf=tf)
    fs = folds(a, lock)
    oos = dict(i=[], r=[], grade=[], dirs=[])
    alone = {g: [] for g in P.GROUPS}
    without = {g: [] for g in P.GROUPS}
    against, chosen, rnd = [], [], []
    for lo, mid, hi in fs:
        p, tab, forced = lab.fit(lo, mid, trials)
        i, r = lab.trades(p, mid, hi)
        dec = lab.last
        res = lab.res(p.stop_floor, p.plan, p.t2)
        chosen.append(dict(train_to=int(mid), test_to=int(hi), preset=p.to_json(), forced=forced, n=len(r), avg=float(r.mean()) if len(r) else None))
        oos["i"] += i.tolist(); oos["r"] += r.tolist(); oos["grade"] += dec["grade"][i].tolist()
        rnd.append(np.nanmean(res[0][lab.open & (lab.tc >= mid) & (lab.tc < hi)]))
        gv = dec["votes"]
        for k, g in enumerate(P.GROUPS):
            j = lab.take(lab.fresh_vote(gv[:, k]) & lab.open, res, mid, hi)
            alone[g] += res[0][j].tolist()
            if g in p.counted:
                q = P.Preset(**{**p.to_json(), "counted": [x for x in p.counted if x != g]})
                if len(q.counted) >= 3:
                    without[g] += lab.trades(q, mid, hi)[1].tolist()
        # is trading against the big direction ever worth it? (tested, not assumed)
        anti = -lab.big
        ar = lab.res(p.stop_floor, p.plan, p.t2, direction=anti, tag="anti")
        ad = P.decide(lab.f, p, lab.ev, anti)
        against += ar[0][lab.take(ad["fire"] & lab.time_ok, ar, mid, hi)].tolist()
    methods = []
    for m in P.MARKET_METHODS[symbol]:
        res = lab.res()
        j = lab.take(lab.fresh_vote(lab.f["votes"][m]) & lab.open, res, a, lock)
        x = res[0][j]
        trials.append(float(x.mean() / x.std()) if len(x) > 20 else 0.0)
        methods.append(dict(method=m, group=P.METHODS[m][0], **stats.summary(x)))
    for d in (alone, without):
        for x in d.values():
            if len(x) > 20:
                trials.append(float(np.mean(x) / np.std(x)))
    if len(against) > 20:
        trials.append(float(np.mean(against) / np.std(against)))
    final, tab, forced = lab.fit(a, lock)
    i = np.array(oos["i"], int)
    r = np.array(oos["r"])
    out.update(folds=chosen, oos=stats.summary(r), oos_r=r.tolist(), oos_t=lab.tc[i].tolist(), oos_grade=oos["grade"],
               oos_session=lab.sess[i].tolist(), oos_regime=lab.f["regime"][i].tolist(),
               random_avg=float(np.mean(rnd)), methods=methods, method_edges=tab,
               alone={g: stats.summary(x) for g, x in alone.items()}, without={g: stats.summary(x) for g, x in without.items()},
               against=stats.summary(against), final=final.to_json(), forced=forced, trials=trials,
               cost=dict(spread=lab.cost.default_spread, slip=lab.cost.slip, commission=lab.cost.commission))
    print(f"{symbol} {tf}: walk-forward {out['oos']}", flush=True)
    return out


def random_runs(lab, res, i, lo, hi, runs=rules.RANDOM_RUNS, seed=5):
    """Random entries with the same stops, targets, sessions and direction mix as the real trades."""
    rng = np.random.default_rng(seed)
    r = res[0]
    pool = lab.open & (lab.tc >= lo) & (lab.tc < hi) & np.isfinite(r)
    tot, n = np.zeros(runs), 0
    for s, d in {(int(lab.sess[k]), int(lab.big[k])) for k in i}:
        need = int(((lab.sess[i] == s) & (lab.big[i] == d)).sum())
        c = r[pool & (lab.sess == s) & (lab.big == d)]
        if len(c):
            tot += rng.choice(c, (runs, need)).sum(1)
            n += need
    return tot / max(n, 1)


def account_fit(symbol, trades, balance=100.0):
    spec = CONTRACT[symbol]
    s = [TR.size(x["entry"], x["stop"], spec, balance) for x in trades]
    if not s:
        return {}
    need = np.array([x["need_balance"] for x in s])
    fit = np.array([x["fits"] for x in s])
    bal, low = balance, balance
    for x, z in zip(trades, s):
        now = TR.size(x["entry"], x["stop"], spec, max(bal, 1))
        if now["fits"]:
            bal += x["r"] * now["risk_usd"]
            low = min(low, bal)
    return dict(signals=len(s), could_take=int(fit.sum()), need50=float(np.percentile(need, 50)), need80=float(np.percentile(need, 80)),
                need95=float(np.percentile(need, 95)), typical_risk=float(np.median([x["risk_usd"] for x in s])),
                end_balance=round(bal, 2), lowest_balance=round(low, 2), verified=spec["verified"], note=spec["note"])


def final_test(symbol, source, tuned, reason="scheduled verdict", lock=None, tuned_on=None):
    """Freeze, then open the locked data once. `lock` and `tuned_on` are set when an already frozen strategy meets new prices."""
    pick = max(tuned, key=lambda x: x["oos"].get("t", -9) if x["oos"].get("n", 0) >= 60 else -9)
    p = P.Preset(**pick["final"])
    a, own_lock, end = lock_time(symbol, source)
    lock = lock or own_lock
    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else []
    seen = [x for x in ledger if x["symbol"] == symbol and x["source"] == source and x["data_end"] == end]
    ledger.append(dict(at=time.strftime("%Y-%m-%d %H:%M"), symbol=symbol, source=source, version=p.version(), lock=lock,
                       data_end=end, reason=reason, times_opened=len(seen) + 1, repeat_of_same=any(x["version"] == p.version() for x in seen)))
    LEDGER.write_text(json.dumps(ledger, indent=1))
    lab = Lab(symbol, p.tf, source, end)
    f, dec = lab.f, P.decide(lab.f, p, lab.ev)
    sig = [s for s in P.signals(f, dec, p, lab.m1, lab.cost, since=lock) if s["status"] != "open"]
    tr = [s for s in sig if s["status"] != "expired"]
    r, t = np.array([s["r"] for s in tr]), np.array([s["t"] for s in tr])
    i = np.array([s["bar"] for s in tr], int)
    res = lab.res(p.stop_floor, p.plan, p.t2)
    rr = random_runs(lab, res, i, lock, end) if len(i) else np.zeros(1)
    def alt(cost=None, plan=None):
        q = P.Preset(**{**p.to_json(), **(dict(plan=plan[0], t2=plan[1]) if plan else {})})
        m1 = lab.m1
        if cost is not None and cost.spread_mult == 1.0:
            m1 = {**m1, "sp": np.full(len(m1["sp"]), cost.default_spread)}
        return np.array([s["r"] for s in P.signals(f, P.decide(f, q, lab.ev), q, m1, cost or lab.cost, since=lock) if s["status"] not in ("open", "expired")])
    worse = alt(lab.cost.worse())
    boot = stats.boot_weeks(r, t)
    k = max(rules.BEST_MIN_REMOVED, int(np.ceil(rules.BEST_SHARE_REMOVED * len(r))))
    trimmed = float(np.sort(r)[:-k].mean()) if len(r) > k else -1.0
    q = np.array([x.astype("datetime64[M]").astype(int) // 3 for x in t.astype("datetime64[s]")]) if len(t) else np.zeros(0, int)
    qs = [float(r[q == z].sum()) for z in np.unique(q)]
    trials = [x for u in tuned for x in u["trials"]]
    old = REPORTS / f"discarded_trials_{tuned_on or source}.json"        # variations from runs that were thrown away still count
    trials += json.loads(old.read_text()).get(symbol, []) if old.exists() else []
    dsr = stats.deflated_sharpe(np.array(pick["oos_r"]), trials)
    avg = float(r.mean()) if len(r) else -1.0
    checks = dict(trades=len(r) >= rules.MIN_TRADES, profit=avg > 0, luck=bool(boot[0] is not None and boot[0] > 0),
                  random=bool(avg > np.percentile(rr, rules.RANDOM_PCT)),
                  few=bool(trimmed > 0 and qs and np.mean(np.array(qs) > 0) >= rules.QUARTERS_POSITIVE),
                  costs=bool(len(worse) and worse.mean() > 0), tries=bool(dsr >= rules.DSR_MIN))
    v = rules.verdict(checks, avg > float(rr.mean()))
    p.verdict = v
    PRESETS.mkdir(exist_ok=True)
    (PRESETS / f"{symbol}.json").write_text(json.dumps(p.to_json(), indent=1))
    by = lambda key: {str(z): stats.summary([s["r"] for s in tr if key(s) == z]) for z in sorted({key(s) for s in tr})}
    grp = {}
    for n, g in enumerate(P.GROUPS):
        a_, b_ = [s["r"] for s in tr if s["votes"][n] == s["dir"]], [s["r"] for s in tr if s["votes"][n] not in (s["dir"], 9)]
        grp[g] = dict(agreed=stats.summary(a_), did_not=stats.summary(b_), counted=g in p.counted)
    alts = {}
    for nm, pl in (("two targets (1R and 3R)", ("two", 3.0)), ("two targets (1R and 4R)", ("two", 4.0)), ("single exit at 2R", ("one", 2.0))):
        alts[nm] = stats.summary(alt(plan=pl))
    out = dict(symbol=symbol, source=source, tuned_on=tuned_on or source, verdict=v, checks=checks, preset=p.to_json(), version=p.version(), lock=lock, start=a, end=end,
               main=stats.summary(r), boot=boot, random=dict(avg=float(rr.mean()), p95=float(np.percentile(rr, 95)), beat=float((avg > rr).mean())),
               worse=stats.summary(worse), cheap=stats.summary(alt(cheap_cost(symbol))), free=stats.summary(alt(TR.Cost(0.0, 0.0, 0.0))), trimmed=trimmed, quarters=qs, dsr=dsr, variations=len(trials),
               risk=stats.shuffle_risk(r), by_session=by(lambda s: S.NAMES[s["session"]]), by_grade=by(lambda s: s["grade"]),
               by_year=by(lambda s: str(np.datetime64(s["t"], "s"))[:4]), by_regime=by(lambda s: P.REGIMES[s["regime"]]), by_group=grp,
               by_direction=by(lambda s: "Buy" if s["dir"] > 0 else "Sell"), plans=alts, expired=len(sig) - len(tr),
               fit=account_fit(symbol, tr), need_trades=stats.trades_needed(r), weekly=round(len(r) / max((end - lock) / 604800, 1), 2),
               cost=dict(spread=lab.cost.default_spread, slip=lab.cost.slip, commission=lab.cost.commission), trades=sig,
               tuned=[{k: z for k, z in u.items() if k not in ("trials", "oos_r", "oos_t")} for u in tuned],
               oos=dict(tf=pick["tf"], r=pick["oos_r"], t=pick["oos_t"], grade=pick["oos_grade"], session=pick["oos_session"]))
    (REPORTS / f"result_{symbol}_{source}.json").write_text(json.dumps(out))
    print(f"\n{symbol}: {v}  {out['main']}\n  checks {checks}", flush=True)
    return out


def frozen_one(a):
    s, source = a
    first = json.loads((REPORTS / f"result_{s}_histdata.json").read_text())
    tuned = json.loads((REPORTS / "tuning_histdata.json").read_text())[s]
    now = P.Preset(**json.loads((PRESETS / f"{s}.json").read_text())).version()
    pick = max(tuned, key=lambda x: x["oos"].get("t", -9) if x["oos"].get("n", 0) >= 60 else -9)
    if not now == first["version"] == P.Preset(**pick["final"]).version():
        raise SystemExit(f"{s}: the strategy in use is not the one that was frozen, so this would not be a fair repeat.")
    return final_test(s, source, tuned, "same frozen strategy on Pepperstone prices, same period", first["lock"], "histdata")


def frozen(ms, source):
    """The strategy was tuned and frozen on HistData. Run it, unchanged, on the broker's prices. One market at a time: they share the ledger."""
    if source == "histdata":
        raise SystemExit("--frozen repeats the test on other prices. Add --source mt5.")
    old = REPORTS / "backtest_report.html"
    keep = REPORTS / "backtest_report_histdata.html"
    if old.exists() and not keep.exists():
        keep.write_bytes(old.read_bytes())
    for s in ms:
        frozen_one((s, source))
    from .report import write
    write(source)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="histdata", choices=["histdata", "mt5"])
    ap.add_argument("--markets", default=",".join(MARKETS))
    ap.add_argument("--tune-only", action="store_true", help="stop before opening the locked data")
    ap.add_argument("--reuse", action="store_true", help="skip tuning and use the saved tuning results")
    ap.add_argument("--frozen", action="store_true", help="no tuning: test the current strategy, unchanged, on --source prices over the same locked period")
    z = ap.parse_args()
    ms = z.markets.split(",")
    t0 = time.time()
    if z.frozen:
        frozen(ms, z.source)
        print(f"done in {time.time() - t0:.0f}s")
        return
    jobs = [(s, tf, z.source) for s in ms for tf in ENTRY_TFS]
    if z.reuse:
        saved = json.loads((REPORTS / f"tuning_{z.source}.json").read_text())
        tuned = [u for s in ms for u in saved[s]]
    else:
        with ProcessPoolExecutor(min(len(jobs), max(1, (os.cpu_count() or 4) // 2))) as ex:
            tuned = list(ex.map(tune_one, jobs))
    for path, new in ((f"tuning_{z.source}.json", {s: [u for u in tuned if u["symbol"] == s] for s in ms}),
                      ("variations.json", {s: sum(len(u["trials"]) for u in tuned if u["symbol"] == s) for s in ms})):
        q = REPORTS / path
        q.write_text(json.dumps({**(json.loads(q.read_text()) if q.exists() else {}), **new}))
    if not z.tune_only:
        for s in ms:
            final_test(s, z.source, [u for u in tuned if u["symbol"] == s])
        from .report import write
        write(z.source)
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
