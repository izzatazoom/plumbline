"""High-impact US events. History for the backtest, a free live calendar, and times you add by hand."""
import csv, datetime as dt, json, re, time
from zoneinfo import ZoneInfo
import numpy as np
import polars as pl
from .config import DATA, RAW, ROOT

NY = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
HIST = DATA / "news_history.json"
LIVE_CACHE = DATA / "news_live.json"
MANUAL = DATA / "news_manual.json"
LIVE_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

# One list decides what counts as high impact, for history and live alike.
RULES = [  # (pattern, plain name, usual New York time)
    (r"non-?farm (employment change|payrolls)|^jobs report|employment situation", "Jobs report", "08:30"),
    (r"^(core )?cpi|consumer price index", "Inflation (CPI)", "08:30"),
    (r"^(core )?ppi|producer price index", "Producer prices (PPI)", "08:30"),
    (r"^(core )?retail sales( m/m| \(advance\))", "Retail sales", "08:30"),
    (r"^unemployment claims", "Weekly jobless claims", "08:30"),
    (r"^advance gdp q|gdp \(advance", "Economic growth (GDP)", "08:30"),
    (r"^core pce|\(pce\)", "Inflation (PCE)", "08:30"),
    (r"^ism manufacturing pmi", "Factory survey (ISM)", "10:00"),
    (r"^ism (non-manufacturing|services) pmi", "Services survey (ISM)", "10:00"),
    (r"^federal funds rate|^fomc (statement|rate decision)", "Fed interest-rate decision", "14:00"),
    (r"^fomc press conference", "Fed press conference", "14:30"),
]


def classify(name):
    if re.search(r"\badp\b|cleveland|flash", name, re.I):
        return None
    for pat, plain, hhmm in RULES:
        if re.search(pat, name.strip(), re.I):
            return plain, hhmm
    return None


def _ny(date, hhmm):
    h, m = map(int, hhmm.split(":"))
    return int(dt.datetime(date.year, date.month, date.day, h, m, tzinfo=NY).timestamp())


def _business_day(y, m, n, holidays):
    d, k = dt.date(y, m, 1), 0
    while True:
        if d.weekday() < 5 and d not in holidays:
            k += 1
            if k == n:
                return d
        d += dt.timedelta(1)


def build_history():
    """Merge the archive (dates good, many times broken) with official agency schedules."""
    out = {}
    def add(ts, name):
        out[(int(ts), name)] = 1
    arch_end = dt.date(2025, 4, 7)
    f = pl.read_csv(RAW / "ff.csv", infer_schema_length=0).filter(pl.col("Currency") == "USD")
    for x, e in zip(f["DateTime"], f["Event"]):
        c = classify(e)
        if not c:
            continue
        plain, hhmm = c
        if x[11:16] == "00:00":
            add(_ny(dt.date.fromisoformat(x[:10]), hhmm), plain)     # time missing in the archive: use the fixed release time
        else:
            t = dt.datetime.fromisoformat(x)
            std = _ny(t.astimezone(NY).date(), hhmm)
            add(std if abs(t.timestamp() - std) <= 5400 else t.timestamp(), plain)
    with open(ROOT / "engine/data/official_releases_2025.csv") as fh:
        for r in csv.DictReader(fh):
            c = classify(r["event"])
            add(_ny(dt.date.fromisoformat(r["date"]), r["time_ny"]), c[0])
    with open(RAW / "xoomar.csv", encoding="utf8") as fh:
        for r in csv.DictReader(fh):
            c = classify(r["event_name"])
            t = dt.datetime.fromisoformat(r["scheduled_at"].replace("Z", "+00:00"))
            if c and t.date() > arch_end:
                add(t.timestamp(), c[0])
                if "rate decision" in r["event_name"].lower():
                    add(t.timestamp() + 1800, "Fed press conference")
    # Weekly claims (Thursdays) and ISM surveys (1st and 3rd business day) follow fixed rules after the archive ends.
    hol = {dt.date(y, *md) for y in (2025, 2026) for md in ((1, 1), (7, 4), (12, 25))} | {
        dt.date(2025, 9, 1), dt.date(2026, 9, 7), dt.date(2026, 7, 3), dt.date(2025, 5, 26), dt.date(2026, 5, 25)}
    d = arch_end + dt.timedelta(1)
    end = dt.date.today()
    while d <= end:
        if d.weekday() == 3:
            add(_ny(d - dt.timedelta(1) if d in hol else d, "08:30"), "Weekly jobless claims")
        d += dt.timedelta(1)
    for y in (2025, 2026):
        for m in range(1, 13):
            for n, nm in ((1, "Factory survey (ISM)"), (3, "Services survey (ISM)")):
                b = _business_day(y, m, n, hol)
                if arch_end < b <= end:
                    add(_ny(b, "10:00"), nm)
    rows = sorted({"t": t, "name": n} .items() for t, n in out)
    rows = [dict(r) for r in rows]
    HIST.write_text(json.dumps(rows))
    return rows


def history():
    return json.loads(HIST.read_text()) if HIST.exists() else []


def times(rows=None):
    rows = history() if rows is None else rows
    return np.array(sorted({r["t"] for r in rows}), dtype=np.int64)


COVERAGE = ("Event times come from a public Forex Factory archive to April 2025 and official BLS/Fed/BEA schedules after that. "
            "From April to December 2025, retail sales, GDP and PCE dates are missing, so a few signals near those releases were not paused.")


def paused(t, ev, minutes=30):
    """True where a high-impact event falls within `minutes` either side."""
    t = np.asarray(t, dtype=np.int64)
    if len(ev) == 0:
        return np.zeros(len(t), bool)
    s = minutes * 60
    return np.searchsorted(ev, t + s, side="right") > np.searchsorted(ev, t - s, side="left")


def live(max_age=3 * 3600):
    """This week's events. Returns (rows, status). The free feed asks for at most a few reads an hour."""
    import httpx
    old = json.loads(LIVE_CACHE.read_text()) if LIVE_CACHE.exists() else None
    status = "ok"
    if not old or time.time() - old["at"] > max_age:
        try:
            r = httpx.get(LIVE_URL, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            rows = []
            for e in r.json():
                if e.get("country") != "USD":
                    continue
                c = classify(e["title"])
                if c or e.get("impact") == "High":
                    rows.append(dict(t=int(dt.datetime.fromisoformat(e["date"]).timestamp()), name=c[0] if c else e["title"]))
            old = dict(at=time.time(), rows=rows)
            LIVE_CACHE.write_text(json.dumps(old))
        except Exception as e:
            status = "failed"
    if old and time.time() - old["at"] > 36 * 3600:
        status = "failed"
    rows = (old or {}).get("rows", []) + manual()
    seen, uniq = set(), []
    for r in sorted(rows, key=lambda r: r["t"]):
        if (r["t"], r["name"]) not in seen:
            seen.add((r["t"], r["name"]))
            uniq.append(r)
    return uniq, status if old or status == "failed" else "failed"


def manual():
    return json.loads(MANUAL.read_text()) if MANUAL.exists() else []


def set_manual(rows):
    MANUAL.write_text(json.dumps([dict(t=int(r["t"]), name=str(r["name"])[:80], manual=True) for r in rows]))


if __name__ == "__main__":
    r = build_history()
    print(len(r), dt.datetime.fromtimestamp(r[0]["t"], UTC), dt.datetime.fromtimestamp(r[-1]["t"], UTC))
