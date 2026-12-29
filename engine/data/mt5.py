"""Pepperstone MT5 prices, read-only. Needs the MT5 desktop terminal open and logged in (demo or investor password).

This module asks MT5 for prices and symbol facts. It contains nothing that can place or change a trade.
"""
import re, time
import numpy as np
from ..config import CONTRACT, GOLD, NAS
from ..timeutil import server_time, server_to_utc
from . import store

PATTERNS = {GOLD: [r"^XAUUSD$", r"^XAUUSD[._-]?\w{0,4}$", r"^GOLD$"],
            NAS: [r"^NAS100$", r"^NAS100[._-]?\w{0,4}$", r"^US100", r"^USTEC", r"^NDX100"],
            "USDX": [r"^USDX", r"^DXY", r"^USDINDEX", r"^DX[._-]"]}


class Mt5Error(RuntimeError):
    pass


class Mt5Source:
    name = "mt5"
    label = "Pepperstone prices"
    program = "MT5"

    def __init__(self):
        self.mt5 = None
        self.symbols = {}
        self.clock_ok = True

    def connect(self):
        try:
            import MetaTrader5 as mt5
        except ImportError as e:
            raise Mt5Error("The MetaTrader5 package is not available on this computer.") from e
        if not mt5.initialize(timeout=8000):
            raise Mt5Error(f"MT5 is not open or not logged in ({mt5.last_error()[1]}).")
        self.mt5 = mt5
        names = [s.name for s in (mt5.symbols_get() or [])]
        self.symbols = detect(names)
        for k in (GOLD, NAS):
            if k not in self.symbols:
                raise Mt5Error(f"Could not find {k} in your MT5 symbols.")
        for s in self.symbols.values():
            mt5.symbol_select(s, True)
        acc = mt5.account_info()
        self.account = dict(server=acc.server, demo=acc.trade_mode == 0, currency=acc.currency) if acc else {}
        self._check_clock()
        return self

    def _check_clock(self):
        """MT5 stamps are broker time. Confirm the New York + 7h assumption using a live tick."""
        t = self.mt5.symbol_info_tick(self.symbols[GOLD])
        if t and abs(time.time() - server_to_utc([t.time])[0]) < 3 * 86400:
            drift = (server_to_utc([t.time])[0] - time.time()) / 3600
            fresh = abs(drift - round(drift)) < 0.05
            self.clock_ok = not (fresh and 1 <= abs(round(drift)) <= 12 and drift > 0)

    def _info(self, sym):
        i = self.mt5.symbol_info(self.symbols[sym])
        if i is None:                                  # MT5 answers with nothing while it is closing or starting
            raise Mt5Error("MT5 stopped answering. It may be closed or still starting.")
        return i

    def spec(self, sym):
        i = self._info(sym)
        d = dict(CONTRACT[sym])
        d.update(contract_size=i.trade_contract_size, tick_size=i.trade_tick_size or i.point, tick_value=i.trade_tick_value,
                 min_lot=i.volume_min, lot_step=i.volume_step, digits=i.digits, verified=True, broker_symbol=i.name,
                 swap_long=i.swap_long, swap_short=i.swap_short, note="Read from your MT5 terminal.")
        return d

    def tick(self, sym):
        t = self.mt5.symbol_info_tick(self.symbols[sym])
        return dict(t=int(server_to_utc([t.time])[0]), bid=t.bid, ask=t.ask) if t and t.bid else None

    def m1(self, sym, start, end):
        """Closed M1 candles between two UTC times."""
        if sym not in self.symbols:
            return None
        import datetime as dt
        name = self.symbols[sym]
        point = self._info(sym).point
        rows, a = [], int(server_time([start])[0])
        z = int(server_time([end])[0])
        while a < z:                                   # month by month: big requests are often refused
            b = min(a + 30 * 86400, z)
            r = self.mt5.copy_rates_range(name, self.mt5.TIMEFRAME_M1, dt.datetime.fromtimestamp(a, dt.timezone.utc),
                                          dt.datetime.fromtimestamp(b, dt.timezone.utc))
            if r is not None and len(r):
                rows.append(r)
            a = b
        if not rows:
            return None
        r = np.concatenate(rows)
        _, k = np.unique(r["time"], return_index=True)
        r = r[k]
        f = dict(t=server_to_utc(r["time"].astype(np.int64)), o=r["open"], h=r["high"], l=r["low"], c=r["close"],
                 v=r["tick_volume"].astype(float), sp=r["spread"] * point)
        f = {q: np.asarray(x, np.int64 if q == "t" else float).copy() for q, x in f.items()}
        f["sp"][f["sp"] <= 0] = np.nan
        f["tc"] = f["t"] + 60
        ok = (f["tc"] <= time.time()) & np.r_[True, np.diff(f["t"]) > 0]
        return {q: x[ok] for q, x in f.items()}


def detect(names):
    out = {}
    for k, pats in PATTERNS.items():
        for p in pats:
            hit = sorted((n for n in names if re.match(p, n, re.I)), key=len)
            if hit:
                out[k] = hit[0]
                break
    return out


def compare(a, b):
    """How well two price sources agree where they overlap."""
    t, i, j = np.intersect1d(a["t"], b["t"], return_indices=True)
    if len(t) < 1000:
        return dict(minutes=int(len(t)), ok=False, text="Not enough overlap to compare.")
    d = a["c"][i] / b["c"][j] - 1
    r = np.corrcoef(np.diff(np.log(a["c"][i])), np.diff(np.log(b["c"][j])))[0, 1]
    med, p95 = float(np.median(np.abs(d))), float(np.percentile(np.abs(d), 95))
    ok = med < 0.001 and r > 0.8
    return dict(minutes=int(len(t)), median_diff_pct=round(med * 100, 4), p95_diff_pct=round(p95 * 100, 4), correlation=round(float(r), 4), ok=bool(ok),
                text=f"Typical difference {med * 100:.3f}%, minute-by-minute match {r:.2f}.")


def sync(src, sym, years=12, full=False):
    """Download everything MT5 has. Older history is filled from HistData only when the two sources match.
    full=True downloads the whole history again instead of only the newest part."""
    now = int(time.time())
    p = store.path(sym, "mt5")
    old = store.load_m1(sym, "mt5") if p.exists() and not full else None
    start = int(old["t"][-1]) if old is not None else now - int(years * 365.25 * 86400)
    new = src.m1(sym, start, now)
    if new is None:
        if old is None:
            raise Mt5Error(f"MT5 returned no {sym} history. In MT5: Tools > Options > Charts > Max bars in chart = Unlimited, then reopen.")
        return dict(added=0)
    info = dict(added=int(len(new["t"])), first=str(np.datetime64(int(new["t"][0]), "s")), biggest_gap_days=round(float(np.diff(new["t"]).max(initial=0)) / 86400, 1))
    if old is None:
        base = store.path(sym, "histdata")
        if base.exists():
            h = store.load_m1(sym, "histdata")
            info["match"] = compare(h, new)
            if info["match"]["ok"]:
                k = int(np.searchsorted(h["t"], new["t"][0]))
                h = {q: x[:k] for q, x in h.items()}
                info["filled_before"] = int(new["t"][0])
                new = {q: np.concatenate([h[q], new[q]]) for q in new}
        f = new
    else:
        k = int(np.searchsorted(old["t"], new["t"][0]))
        f = {q: np.concatenate([old[q][:k], new[q]]) for q in old}
    store.save_m1(sym, "mt5", f)
    return info


if __name__ == "__main__":
    import sys
    s = Mt5Source().connect()
    print("Connected:", s.account, s.symbols, "clock ok:", s.clock_ok)
    for k in s.symbols:
        print(k, sync(s, k, full="--full" in sys.argv), flush=True)
