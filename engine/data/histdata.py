"""HistData.com: free 1-minute bid candles and bid/ask ticks. Labelled "Not Pepperstone prices"."""
import io, re, sys, time, zipfile, datetime as dt
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import httpx
import numpy as np
import polars as pl
from ..config import RAW, GOLD, NAS
from ..timeutil import est_fixed_to_utc

BASE = "https://www.histdata.com"
CODES = {GOLD: "xauusd", NAS: "nsxusd", "USDX": "udxusd"}
FIRST = {GOLD: 2009, NAS: 2010, "USDX": 2010}
UA = {"User-Agent": "Mozilla/5.0"}


def fetch(kind, code, year, month=None, tries=4):
    page = f"{BASE}/download-free-forex-historical-data/?/ascii/{kind}/{code}/{year}" + (f"/{month}" if month else "")
    for k in range(tries):
        try:
            with httpx.Client(headers=UA, timeout=120, follow_redirects=True) as c:
                html = c.get(page).text
                form = {}
                for f in ("tk", "date", "datemonth", "platform", "timeframe", "fxpair"):
                    m = re.search(rf'id="{f}" value="([^"]*)"', html)
                    if not m:
                        return None  # this period is not published
                    form[f] = m.group(1)
                r = c.post(f"{BASE}/get.php", data=form, headers={"Referer": page})
                z = zipfile.ZipFile(io.BytesIO(r.content))
                return z.read(next(n for n in z.namelist() if n.endswith(".csv")))
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(3 * (k + 1))


def _stamp(s, fmt):
    return s.str.strptime(pl.Datetime("ms"), fmt).dt.epoch("s")


def parse_m1(raw):
    d = pl.read_csv(raw, separator=";", has_header=False, new_columns=["t", "o", "h", "l", "c", "v"],
                    schema_overrides={"t": pl.String, "o": pl.Float64, "h": pl.Float64, "l": pl.Float64, "c": pl.Float64})
    d = d.with_columns(_stamp(pl.col("t"), "%Y%m%d %H%M%S"))
    return d.with_columns(pl.Series("t", est_fixed_to_utc(d["t"].to_numpy()))).drop("v")


def parse_ticks(raw):
    """Collapse ticks to one row a minute: number of price updates and the average spread."""
    d = pl.read_csv(raw, has_header=False, new_columns=["t", "b", "a", "v"],
                    schema_overrides={"t": pl.String, "b": pl.Float64, "a": pl.Float64})
    d = d.with_columns(m=pl.col("t").str.slice(0, 13)).group_by("m").agg(
        n=pl.len().cast(pl.Int32), spread=(pl.col("a") - pl.col("b")).median())
    d = d.with_columns(t=_stamp(pl.col("m") + "00", "%Y%m%d %H%M%S")).drop("m").sort("t")
    return d.with_columns(pl.Series("t", est_fixed_to_utc(d["t"].to_numpy()))).select("t", "n", "spread")


def job(a):
    kind, sym, y, m = a
    out = RAW / f"{sym}_{kind}_{y}{f'{m:02d}' if m else ''}.parquet"
    if out.exists():
        return f"have {out.name}"
    raw = fetch("1-minute-bar-quotes" if kind == "M1" else "tick-data-quotes", CODES[sym], y, m)
    if raw is None:
        return f"NONE {out.name}"
    d = (parse_m1 if kind == "M1" else parse_ticks)(raw)
    tmp = out.with_suffix(".tmp")
    d.write_parquet(tmp)
    tmp.replace(out)
    return f"ok   {out.name} {d.height}"


def plan(kind, syms, y0=None):
    today = dt.date.today()
    jobs = []
    for s in syms:
        for y in range(max(FIRST[s], y0 or 0), today.year + 1):
            if kind == "M1" and y < today.year:
                jobs.append((kind, s, y, None))
            else:
                last = today.month if y == today.year else 12
                jobs += [(kind, s, y, m) for m in range(1, last + 1)]
    return jobs


def _safe(j):
    try:
        return job(j)
    except Exception as e:
        return f"FAIL {j} {e!r}"[:200]


def download(kind, syms, y0=None, workers=3):
    """Three at a time on purpose: it is a free site."""
    jobs = plan(kind, syms, y0)
    Pool = ThreadPoolExecutor if kind == "M1" else ProcessPoolExecutor
    with Pool(workers) as ex:
        for r in ex.map(_safe, jobs):
            print(r, flush=True)


if __name__ == "__main__":
    kind, syms = sys.argv[1], sys.argv[2].split(",")
    download(kind, syms, int(sys.argv[3]) if len(sys.argv) > 3 else None)
