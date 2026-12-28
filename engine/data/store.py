"""Candle store: builds clean M1 Parquet files and resamples to every other timeframe.

A Frame is a dict of numpy arrays: t (open time, UTC seconds), tc (close time), o h l c (bid prices),
v (tick volume, NaN when unknown) and sp (average spread, NaN when unknown).
Resampling happens in broker ("server") time so H4/D1/W1/MN candles match Pepperstone's MT5 chart.
"""
import json
import numpy as np
import polars as pl
from ..config import CANDLES, RAW, TF_MIN
from ..timeutil import NY, server_time, server_to_utc, wall_to_utc, to_wall

COLS = ("t", "o", "h", "l", "c", "v", "sp")


def path(sym, source):
    return CANDLES / f"{sym}_{source}_M1.parquet"


def save_m1(sym, source, f):
    p = path(sym, source)
    tmp = p.with_suffix(".tmp")
    pl.DataFrame({k: f[k] for k in COLS}).write_parquet(tmp)
    tmp.replace(p)


def load_m1(sym, source="histdata", start=None, end=None):
    d = pl.scan_parquet(path(sym, source))
    if start is not None:
        d = d.filter(pl.col("t") >= int(start))
    if end is not None:
        d = d.filter(pl.col("t") < int(end))
    d = d.collect()
    f = {k: d[k].to_numpy().astype(np.int64 if k == "t" else np.float64) for k in COLS}
    f["tc"] = f["t"] + 60
    return f


def cut(f, end):
    """Everything that had closed by `end`."""
    n = int(np.searchsorted(f["tc"], end, side="right"))
    return {k: a[:n] for k, a in f.items()}


def bucket(t, tf):
    """Open time and close time (both UTC) of the candle that contains each minute."""
    if tf in ("M1", "M5", "M15", "M30", "H1"):
        s = TF_MIN[tf] * 60
        b = t // s * s
        return b, b + s
    s = server_time(t)
    if tf == "H4":
        b, e = s // 14400 * 14400, None
        e = b + 14400
    elif tf == "D1":
        b = s // 86400 * 86400
        e = b + 86400
    elif tf == "W1":
        d = s // 86400
        b = (d - (d + 3) % 7) * 86400          # Monday 00:00 server
        e = b + 7 * 86400
    elif tf == "MN":
        m = (s // 86400).astype("datetime64[D]").astype("datetime64[M]")
        b = m.astype("datetime64[D]").astype(np.int64) * 86400
        e = (m + np.timedelta64(1, "M")).astype("datetime64[D]").astype(np.int64) * 86400
    else:
        raise ValueError(tf)
    ub, ib = np.unique(b, return_inverse=True)
    ue, ie = np.unique(e, return_inverse=True)
    return server_to_utc(ub)[ib], server_to_utc(ue)[ie]


def resample(m1, tf):
    if tf == "M1" or len(m1["t"]) == 0:
        return m1
    b, e = bucket(m1["t"], tf)
    i = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])
    j = np.r_[i[1:], len(b)] - 1
    v = m1["v"]
    ok = np.isfinite(v)
    vs, vn = np.add.reduceat(np.where(ok, v, 0.0), i), np.add.reduceat(ok.astype(float), i)
    sp = m1["sp"]
    oks = np.isfinite(sp)
    ss, sn = np.add.reduceat(np.where(oks, sp, 0.0), i), np.add.reduceat(oks.astype(float), i)
    with np.errstate(invalid="ignore", divide="ignore"):
        return dict(t=b[i], tc=e[i], o=m1["o"][i], h=np.maximum.reduceat(m1["h"], i),
                    l=np.minimum.reduceat(m1["l"], i), c=m1["c"][j],
                    v=np.where(vn > 0, vs, np.nan), sp=np.where(sn > 0, ss / sn, np.nan))


def quality(sym, f, dropped):
    """Plain facts about the data, saved for the report."""
    t = f["t"]
    gaps = np.diff(t)
    wall = to_wall(t[:-1], NY)
    dow = (wall // 86400 + 3) % 7
    weekend = (dow >= 4) & (gaps > 30 * 3600)
    daily = gaps <= 3 * 3600
    big = np.flatnonzero(~weekend & ~daily & (gaps > 3 * 3600))
    rng = lambda x: str(np.datetime64(int(x), "s"))[:16]
    return dict(symbol=sym, first=rng(t[0]), last=rng(t[-1]), minutes=int(len(t)), **dropped,
                gaps_over_3h_not_weekend=int(len(big)),
                biggest_gaps=[dict(start=rng(t[k]), hours=round(int(gaps[k]) / 3600, 1))
                              for k in big[np.argsort(-gaps[big])][:8]],
                tick_volume_share=round(float(np.isfinite(f["v"]).mean()), 4))


def build_histdata(sym):
    """Merge raw HistData files into one clean M1 file.

    HistData documents its stamps as fixed EST. The data says otherwise: the daily break and the 08:30
    jobs-report spike sit at the same file time in summer and winter, so stamps are New York wall time.
    The raw files hold (file time + 5h); undo that, then convert from New York time properly.
    """
    fs = sorted(RAW.glob(f"{sym}_M1_*.parquet"))
    d = pl.concat([pl.read_parquet(x) for x in fs]).sort("t")
    n0 = d.height
    d = d.unique("t", keep="first", maintain_order=True)
    dup = n0 - d.height
    ticks = sorted(RAW.glob(f"{sym}_T_*.parquet"))
    if ticks:
        k = pl.concat([pl.read_parquet(x) for x in ticks]).unique("t", keep="first")
        d = d.join(k, on="t", how="left").sort("t")
    else:
        d = d.with_columns(n=pl.lit(None, pl.Float64), spread=pl.lit(None, pl.Float64))
    f = {k: d[k].to_numpy().astype(float) for k in "ohlc"}
    f["t"] = wall_to_utc(d["t"].to_numpy() - 5 * 3600, NY)
    f["v"] = d["n"].cast(pl.Float64).fill_null(float("nan")).to_numpy().copy()
    f["sp"] = d["spread"].cast(pl.Float64).fill_null(float("nan")).to_numpy().copy()
    o, h, l, c = (f[k] for k in "ohlc")
    bad = (h < l) | (c > h) | (c < l) | (o > h) | (o < l) | ~(l > 0)
    # A bad print: far from the median of its neighbours, on both sides (a real move does not snap back).
    med = np.full(len(c), np.nan)
    w = np.lib.stride_tricks.sliding_window_view(c, 7)
    med[3:-3] = np.median(w, axis=1)
    with np.errstate(invalid="ignore"):
        spike = np.maximum(np.abs(h / med - 1), np.abs(l / med - 1)) > (0.05 if sym != "USDX" else 0.02)
    order = np.r_[True, np.diff(f["t"]) > 0]
    keep = ~bad & ~spike & order
    f = {k: a[keep] for k, a in f.items()}
    f["tc"] = f["t"] + 60
    f["sp"][~((f["sp"] > 0) & (f["sp"] < 0.01 * f["c"]))] = np.nan
    save_m1(sym, "histdata", f)
    q = quality(sym, f, dict(duplicates_removed=int(dup), bad_candles_removed=int(bad.sum()),
                             spikes_removed=int((spike & ~bad).sum()), time_order_fixed=int((~order).sum())))
    (CANDLES / f"{sym}_quality.json").write_text(json.dumps(q, indent=1))
    return q


if __name__ == "__main__":
    import sys
    for s in sys.argv[1].split(","):
        print(json.dumps(build_histdata(s), indent=1))
