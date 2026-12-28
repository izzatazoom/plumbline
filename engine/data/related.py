"""Related markets: dollar index (1-minute, HistData) and daily US 10-year yield, Apple and Nvidia (Yahoo).

Daily values are used only after that day's close, so nothing leaks from the future.
"""
import json, time
import httpx
import numpy as np
from ..config import RAW
from ..timeutil import NY, to_wall, wall_to_utc
from . import store

DAILY = {"TNX": "%5ETNX", "AAPL": "AAPL", "NVDA": "NVDA"}


def refresh_daily():
    """Fetch the newest daily closes. Returns the ones that failed; their old file stays in place."""
    bad = []
    for k in DAILY:
        try:
            _fetch(k)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError):
            bad.append(k)
    return bad


def _fetch(k):
    s = DAILY[k]
    u = (f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval=1d&period1=1230768000&period2={int(time.time())}")
    r = httpx.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    x = r.json()["chart"]["result"][0]
    p = RAW / f"yahoo_{k}.json"
    old = json.loads(p.read_text())["chart"]["result"][0]["timestamp"] if p.exists() else []
    if len(x["timestamp"]) < 0.98 * len(old) or not x["indicators"]["quote"][0]["close"]:
        raise ValueError("incomplete answer")               # never replace good history with a partial one
    tmp = p.with_suffix(".tmp")
    tmp.write_text(r.text)
    tmp.replace(p)


def daily(k, now=None):
    p = RAW / f"yahoo_{k}.json"
    if not p.exists():
        return dict(tc=np.zeros(0, np.int64), c=np.zeros(0))
    r = json.loads(p.read_text())["chart"]["result"][0]
    t = np.array(r["timestamp"], dtype=np.int64)
    q = r["indicators"]["quote"][0]["close"]
    c = np.array([np.nan if x is None else x for x in q], float)
    # usable from 17:00 New York on the bar's own date
    tc = wall_to_utc(to_wall(t, NY) // 86400 * 86400 + 17 * 3600, NY)
    ok = np.isfinite(c) & (tc <= (now or time.time()))
    tc, c = tc[ok], c[ok]
    keep = np.r_[np.diff(tc) > 0, True] if len(tc) else ok[:0]
    return dict(tc=tc[keep], c=c[keep])


def load(symbol, source="histdata", start=None, end=None):
    out = {k: daily(k, end) for k in DAILY}
    if symbol == "XAUUSD":
        for src in (source, "histdata"):
            if store.path("USDX", src).exists():
                out["USDX"] = store.load_m1("USDX", src, start, end)
                break
    return out
