"""The four-week live test on demo: frozen settings, automatic record, and a verdict against the backtest."""
import json, time
import numpy as np
from engine import trade as TR
from engine.backtest import stats
from engine.config import MARKETS, REPORTS
from .live import hours_missed

MIN_DAYS = 28


def needed(market):
    """Trades needed before a judgement is fair, per market, from the backtest's own spread of results."""
    out = {}
    for s in MARKETS:
        r = market.result(s)
        n = (r or {}).get("need_trades")
        out[s] = dict(trades=max(30, min(n or 100, 400)), per_week=(r or {}).get("weekly"), exact=n)
    return out


def start(db, market):
    st = dict(started=time.time(), versions={s: market.presets[s].version() for s in MARKETS}, need=needed(market), restarts=(db.get("demo") or {}).get("restarts", 0))
    old = db.get("demo")
    if old and not old.get("ended"):
        st["restarts"] = old.get("restarts", 0) + 1
    db.set("demo", st)
    return st


def check_frozen(db, market):
    """If the strategy changed, the count starts again."""
    st = db.get("demo")
    if st and not st.get("ended") and st["versions"] != {s: market.presets[s].version() for s in MARKETS}:
        return start(db, market)
    return st


def expected_range(market, sym, n):
    """Where the average of n trades should land if live behaves like the backtest."""
    r = market.result(sym)
    if not r or n < 1:
        return None
    x = np.array([t["r"] for t in r["trades"] if t["status"] not in ("open", "expired")])
    if len(x) < 20:
        return None
    k = np.random.default_rng(1).choice(x, (4000, n)).mean(1)
    return [round(float(v), 3) for v in np.percentile(k, [5, 50, 95])]


def report(db, market, settings, kind="live", now=None, write=True, st=None):
    st = st or db.get("demo")
    if not st:
        return dict(running=False)
    now = now or time.time()
    days = (now - st["started"]) / 86400
    out = dict(running=not st.get("ended"), started=st["started"], days=round(days, 1), min_days=MIN_DAYS, restarts=st.get("restarts", 0), markets={},
               hours=hours_missed(db, st["started"], now), versions=st["versions"])
    ready, stop, enough = [], [], []
    for s in MARKETS:
        sig = [x for x in db.signals(kind, s, lo=int(st["started"])) if x["version"] == st["versions"][s]]
        done = [x for x in sig if x["status"] not in ("open", "expired")][::-1]
        r = [x["r"] for x in done]
        spec = market.specs[s]
        fits = [x for x in done if TR.size(x["entry"], x["stop"], spec, settings["balance"], settings["risk_pct"])["fits"]]
        rng = expected_range(market, s, len(r))
        need = st["need"][s]["trades"]
        avg = float(np.mean(r)) if r else None
        inside = None if not rng or avg is None or len(r) < 10 else ("below" if avg < rng[0] else "above" if avg > rng[2] else "inside")
        passed = (market.result(s) or {}).get("verdict") == "Passed"
        en = days >= MIN_DAYS and len(r) >= need
        enough.append(en)
        ready.append(en and passed and inside in ("inside", "above") and (avg or 0) > 0)
        stop.append(inside == "below")
        out["markets"][s] = dict(summary=stats.summary(r), signals=len(sig), need=need, expected=rng, inside=inside, passed=passed, enough=en,
                                 demo_only=dict(summary=stats.summary([x["r"] for x in done if x not in fits])), fits=stats.summary([x["r"] for x in fits]))
    if any(stop):
        v, why = "stop", "Live results are worse than the backtest said was normal. Do not use real money."
    elif any(ready):
        v, why = "ready", "Live results match the backtest and there are enough trades. The decision is yours."
    else:
        v = "keep testing"
        why = "The time and trade count are reached, but the strategy has not passed its backtest, so it is not ready for real money." if all(enough) else "Not enough days or trades yet to judge fairly."
    out.update(verdict=v, why=why)
    if write and st.get("started") and (all(enough) or v == "stop"):
        (REPORTS / "demo_report.json").write_text(json.dumps(out, indent=1))
        (REPORTS / "demo_report.html").write_text(html(out), encoding="utf8")
    return out


def html(o):
    rows = "".join(f"<tr><td>{s}</td><td>{m['summary'].get('n', 0)} of {m['need']}</td><td>{m['summary'].get('avg', '-')}</td><td>{m['expected'] or '-'}</td><td>{m['inside'] or 'too early'}</td></tr>"
                   for s, m in o["markets"].items())
    return f"""<!doctype html><meta charset=utf8><title>Demo test report</title><style>body{{font:16px/1.55 Inter,system-ui,sans-serif;max-width:760px;margin:48px auto;padding:0 20px;color:#1b1f2a}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:8px 10px;border-bottom:1px solid #ddd}}</style><h1>Demo test: {o['verdict']}</h1><p>{o['why']}</p>
<p>{o['days']} days so far. The engine missed {o['hours']['missed_hours']} of {o['hours']['open_hours']} market hours.</p>
<table><tr><th>Market</th><th>Trades</th><th>Average result (R)</th><th>Expected range (R)</th><th>Compared</th></tr>{rows}</table>"""


def health(db, market):
    """Live monitor: when recent results fall outside the backtest's normal range, the market goes back to Unproven."""
    out = {}
    for s in MARKETS:
        r = [x["r"] for x in db.signals("live", s, limit=60) if x["status"] not in ("open", "expired")]
        rng = expected_range(market, s, len(r)) if len(r) >= 20 else None
        out[s] = dict(n=len(r), avg=round(float(np.mean(r)), 3) if r else None, expected=rng, broken=bool(rng and np.mean(r) < rng[0]))
    return out
