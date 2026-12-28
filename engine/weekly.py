"""Weekend re-test. Tries a fresh version on data neither has seen. The app runs it with --frozen, so it only ever suggests.

python -m engine.weekly --frozen    run the re-test and report
python -m engine.weekly             the same, but switch if the new version clearly wins (only after the owner says yes)
python -m engine.weekly --rollback  go back to the previous settings
"""
import argparse, json, shutil, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from . import pipeline as P
from .backtest import run as R, stats
from .config import ENTRY_TFS, MARKETS, REPORTS

LOG = REPORTS / "change_log.json"
OLD = R.PRESETS / "previous"
HOLD = 26 * 7 * 86400       # the newest 26 weeks judge both versions; the new one is tuned only on what came before


def log(row):
    rows = json.loads(LOG.read_text()) if LOG.exists() else []
    rows.append(dict(at=time.strftime("%Y-%m-%d %H:%M"), **row))
    LOG.write_text(json.dumps(rows, indent=1))
    return row


def _fit(a):
    s, tf, src, lo, cut = a
    lab = R.Lab(s, tf, src, cut)
    trials = []
    p, _, _ = lab.fit(lo, cut - 0.0, trials)
    mid = cut - 1.5 * R.YEAR
    q, _, _ = lab.fit(lo, mid)
    _, r = lab.trades(q, mid, cut)
    return tf, p.to_json(), stats.tstat(r) if len(r) >= 40 else -9.0


def retest(symbol, source, frozen=False):
    p0 = R.PRESETS / f"{symbol}.json"
    cur = P.Preset(**json.loads(p0.read_text()))
    m = R.store.load_m1(symbol, source, start=int(time.time()) - 400 * 86400)
    end = int(m["tc"][-1])
    cut = end - HOLD
    with ProcessPoolExecutor(4) as ex:
        best = max(ex.map(_fit, [(symbol, tf, source, R.STUDY_START, cut) for tf in ENTRY_TFS]), key=lambda x: x[2])
    new = P.Preset(**best[1])
    res = {}
    for n, p in (("current", cur), ("new", new)):
        lab = R.Lab(symbol, p.tf, source, end)
        i, r = lab.trades(p, cut, end)
        res[n] = (r, lab.tc[i])
    a, b = res["current"][0], res["new"][0]
    lo = stats.boot_weeks(b, res["new"][1])[0] if len(b) >= 5 else None
    better = len(b) >= 30 and b.mean() > 0 and lo is not None and lo > (a.mean() if len(a) else 0)
    row = dict(symbol=symbol, source=source, data_to=str(np.datetime64(end, "s"))[:10], current=dict(version=cur.version(), **stats.summary(a)),
               new=dict(version=new.version(), tf=new.tf, counted=new.counted, **stats.summary(b)), clearly_better=bool(better), switched=False)
    if better and not frozen and new.version() != cur.version():
        OLD.mkdir(exist_ok=True)
        shutil.copy(p0, OLD / f"{symbol}_{cur.version()}.json")
        new.verdict = "Unproven"         # a new version must earn its label again
        p0.write_text(json.dumps(new.to_json(), indent=1))
        row["switched"] = True
    row["note"] = ("Switched to the new version. It is Unproven until it passes its own test." if row["switched"] else
                   "A new version looks better. Nothing was changed: it waits for your OK." if better and frozen else
                   "Kept the current version: the new one was not clearly better.")
    return log(row)


def rollback(symbol):
    olds = sorted(OLD.glob(f"{symbol}_*.json"), key=lambda p: p.stat().st_mtime)
    if not olds:
        return log(dict(symbol=symbol, note="Nothing to go back to."))
    shutil.copy(olds[-1], R.PRESETS / f"{symbol}.json")
    olds[-1].unlink()
    return log(dict(symbol=symbol, note="Went back to the previous version.", switched=True))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--source", default=None)
    ap.add_argument("--frozen", action="store_true")
    z = ap.parse_args()
    src = z.source or ("mt5" if all(R.store.path(s, "mt5").exists() for s in MARKETS) else "histdata")
    for s in MARKETS:
        print(json.dumps(rollback(s) if z.rollback else retest(s, src, z.frozen), indent=1))
