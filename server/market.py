"""Loads prices, presets and engine results for the app. All signal logic comes from engine.pipeline."""
import json, threading, time
from collections import OrderedDict
import numpy as np
import polars as pl
from engine import explain as X, news, panel as N, pipeline as P, sessions as S, trade as TR
from engine.backtest.run import PRESETS, base_cost, cheap_cost
from engine.config import ALL_TF, CANDLES, CONTRACT, GOLD, MARKETS, REPORTS, TF_MIN
from engine.data import related, store

WARM = 500 * 86400
LABELS = {"mt5": "Pepperstone prices", "histdata": "Not Pepperstone prices"}


def pick_source():
    return "mt5" if all(store.path(s, "mt5").exists() for s in MARKETS) else "histdata"


class Market:
    def __init__(self, source=None):
        self.source = source or pick_source()
        self.lock = threading.RLock()
        self.frames, self.feats, self.specs = {}, OrderedDict(), {s: dict(CONTRACT[s]) for s in MARKETS}
        self.tail = {}            # live minutes not yet written to disk
        self.ev = news.times()
        self.load_presets()
        self.costs = {}

    def load_presets(self):
        self.presets = {}
        for s in MARKETS:
            p = PRESETS / f"{s}.json"
            self.presets[s] = P.Preset(**json.loads(p.read_text())) if p.exists() else P.Preset(s, "M30", counted=list(P.GROUPS))

    @property
    def label(self):
        return LABELS.get(self.source, "Not Pepperstone prices")

    # ---- candles
    def m1(self, sym, start=None, end=None):
        f = store.load_m1(sym, self.source, start, end)
        t = self.tail.get(sym)
        if t is not None and len(t["t"]) and (end is None or end > t["t"][0]):
            k = (t["t"] > (f["t"][-1] if len(f["t"]) else 0)) & (t["t"] >= (start or 0)) & (t["t"] < (end or 2**60))
            f = {q: np.concatenate([f[q], t[q][k]]) for q in f}
        return f

    def add_minutes(self, sym, f):
        with self.lock:
            t = self.tail.get(sym)
            if t is not None and len(t["t"]):
                k = f["t"] > t["t"][-1]
                f = {q: np.concatenate([t[q], f[q][k]]) for q in t}
            self.tail[sym] = f

    def candles(self, sym, tf, until=None):
        """All closed-or-forming candles for the chart, cached on disk per timeframe. `until` hides everything later."""
        if until is not None:
            f = self.candles(sym, tf)
            k = int(np.searchsorted(f["tc"], until, side="right"))
            start = int(f["t"][k]) if k < len(f["t"]) else until
            m = self.m1(sym, start=start, end=until)
            if not len(m["t"]):
                return {q: f[q][:k] for q in f}
            g = store.resample(m, tf)
            return {q: np.concatenate([f[q][:k], g[q]]) for q in f}
        with self.lock:
            key = (sym, tf)
            if key not in self.frames:
                p, src = CANDLES / f"{sym}_{self.source}_{tf}.parquet", store.path(sym, self.source)
                cols = ("t", "tc", "o", "h", "l", "c", "v")
                if tf == "M1":
                    f = store.load_m1(sym, self.source)
                elif p.exists() and p.stat().st_mtime > src.stat().st_mtime:
                    d = pl.read_parquet(p)
                    f = {k: d[k].to_numpy() for k in cols}
                else:
                    f = store.resample(store.load_m1(sym, self.source), tf)
                    pl.DataFrame({k: f[k] for k in cols}).write_parquet(p)
                self.frames[key] = {k: f[k] for k in cols}
            f = self.frames[key]
            t = self.tail.get(sym)
            if t is None or not len(t["t"]):
                return f
            k0 = int(np.searchsorted(f["tc"], t["t"][0], side="right"))
            back = f["t"][k0] if k0 < len(f["t"]) else t["t"][0]
            g = store.resample(self.m1(sym, start=int(back)), tf)
            return {k: np.concatenate([f[k][:k0], g[k]]) for k in f}

    def page(self, sym, tf, before=None, after=None, limit=1500, until=None):
        f = self.candles(sym, tf, until)
        n = len(f["t"])
        if after is not None:
            a = int(np.searchsorted(f["t"], after, side="right")); b = min(n, a + limit)
        else:
            b = n if before is None else int(np.searchsorted(f["t"], before)); a = max(0, b - limit)
        g = {k: f[k][a:b] for k in f}
        dg = CONTRACT[sym]["digits"]
        r = lambda x: [round(float(z), dg) for z in x]
        return dict(symbol=sym, tf=tf, more=a > 0, t=g["t"].tolist(), o=r(g["o"]), h=r(g["h"]), l=r(g["l"]), c=r(g["c"]),
                    v=[None if z != z else int(z) for z in g["v"].tolist()], end=int(f["tc"][-1]) if n else 0)

    def last_time(self, sym):
        t = self.tail.get(sym)
        if t is not None and len(t["t"]):
            return int(t["tc"][-1])
        key = ("last", sym)
        if key not in self.frames:
            self.frames[key] = int(pl.scan_parquet(store.path(sym, self.source)).select(pl.col("t").max()).collect().item()) + 60
        return self.frames[key]

    # ---- engine
    def cost(self, sym):
        if sym not in self.costs:
            self.costs[sym] = base_cost(sym, store.load_m1(sym, self.source, start=self.last_time(sym) - WARM), self.source)
        return self.costs[sym]

    def related(self, sym, end):
        """Related markets up to `end`, including dollar minutes that are not on disk yet."""
        r = related.load(sym, self.source, end - WARM, end)
        if "USDX" in r and "USDX" in self.tail:
            r["USDX"] = self.m1("USDX", end - WARM, end)
        return r

    def compute(self, sym, end=None, tf=None):
        """Features and decisions for the 500 days up to `end`. Identical to the backtest (see tests)."""
        p = self.presets[sym]
        if tf and tf != p.tf:
            p = P.Preset(**{**p.to_json(), "tf": tf})
        last = self.last_time(sym)
        end = min(end or last, last)
        key = (sym, p.tf, end, p.version())
        with self.lock:
            if key in self.feats:
                self.feats.move_to_end(key)
                return self.feats[key]
            m = self.m1(sym, end - WARM, end)
            f = P.features(sym, p.tf, m, self.related(sym, end))
            out = (f, P.decide(f, p, self.ev), p, m)
            self.feats[key] = out
            while len(self.feats) > 8:
                self.feats.popitem(last=False)
            return out

    def block_end(self, sym, t):
        """Round up to a shared block so nearby requests reuse one calculation. Safe because values never look ahead."""
        return min((int(t) // (14 * 86400) + 1) * 14 * 86400, self.last_time(sym))

    def at(self, sym, t, tf=None):
        """(features, decisions, preset, index of the last candle closed at t)."""
        f, d, p, _ = self.compute(sym, self.block_end(sym, t), tf)
        return f, d, p, int(np.searchsorted(f["tc"], t, side="right")) - 1

    def panel(self, sym, t=None):
        """The strategy panel at the last closed 30-minute candle (or the one closing at t), plus recent majorities."""
        end = (t or self.last_time(sym)) // 1800 * 1800
        key = ("panel", sym, end)
        with self.lock:
            if key in self.feats:
                return self.feats[key]
        f = self.compute(sym, end, N.TF)[0]
        names, v = N.votes(sym, f, self.candles(sym, "D1"), self.candles(sym, "MN"))
        q = N.count(v)
        out = dict(names=names, votes=v[-1], q=q, tc=f["tc"], c=f["c"], new=np.flatnonzero(N.starts(f["tc"], q["way"])))
        with self.lock:
            self.feats[key] = out
        return out

    def panel_way(self, sym, ts):
        """The panel's majority at each time: +1 buy, -1 sell, 0 none. None when it is not known."""
        p, x = REPORTS / f"panel_ways_{sym}.json", self.panel(sym)
        t, w = (np.array(z, np.int64) for z in json.loads(p.read_text())) if p.exists() else (np.zeros(0, np.int64),) * 2
        def one(s):
            if len(x["tc"]) > 20000 and s >= x["tc"][len(x["tc"]) // 2]:          # recent: straight from the live panel
                return int(x["q"]["way"][np.searchsorted(x["tc"], s, side="right") - 1])
            return int(w[np.searchsorted(t, s, side="right") - 1]) if len(t) and s >= t[0] else None
        return [one(s) for s in ts]

    def panel_record(self, sym):
        p = REPORTS / f"panel_{sym}.json"
        return json.loads(p.read_text()) if p.exists() else None

    def explain(self, sig):
        f, d, p, i = self.at(sig["symbol"], sig["t"], sig["tf"])
        return X.build(f, d, p, i, sig)

    def curves(self, sym, tf, lo, hi):
        f, _, _, _ = self.at(sym, hi, tf)
        a, b = np.searchsorted(f["t"], [lo, hi + 1])
        g = lambda k: [None if not np.isfinite(x) else round(float(x), 3) for x in f[k][a:b]]
        return dict(t=f["t"][a:b].tolist(), ema20=g("ema20"), ema50=g("ema50"), vwap=g("vwap"))

    def full_run(self, sym):
        """Every signal the frozen preset gives since 2014, for the chart, replay and track record."""
        from engine.backtest.run import STUDY_START
        p = self.presets[sym]
        last = self.last_time(sym)
        m = store.load_m1(sym, self.source, start=STUDY_START - WARM)
        f, d, sig = P.run(sym, m, related.load(sym, self.source, STUDY_START - WARM, last), self.ev, p, self.cost(sym), since=STUDY_START)
        return sig

    def result(self, sym):
        """The latest backtest. Until one exists on the live prices, show the older-price one, so a bad verdict never vanishes."""
        for src in dict.fromkeys([self.source, "histdata"]):
            p = REPORTS / f"result_{sym}_{src}.json"
            if p.exists():
                r = json.loads(p.read_text())
                if src != self.source and r["verdict"] == "Passed":
                    r["verdict"] = "Unproven"                   # a pass on other prices does not count here
                return r
        return None

    def result_label(self):
        """Which prices the shown backtest used. This can differ from the live prices."""
        used = {r["source"] for r in map(self.result, MARKETS) if r}
        return LABELS["mt5"] if used == {"mt5"} else LABELS["histdata"]
