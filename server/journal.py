"""Trade journal: quick logging, comparison with the system, and plain-statistics patterns."""
import datetime as dt, time
from zoneinfo import ZoneInfo
from engine import sessions as S, trade as TR
from engine.backtest import stats
from . import practice as PA

MOODS = ("Calm", "Confident", "Unsure", "Rushed", "Frustrated", "Tired")
FEW = 30


def add(db, m, b):
    sid = b.get("signal_id")
    sig = next(iter(db.signals(ids=[sid])), None) if sid else None
    lots, entry, ex = (float(b[k]) if b.get(k) not in (None, "") else None for k in ("lots", "entry", "exit"))
    sym = sig["symbol"] if sig else b.get("symbol")
    if sym not in m.specs:
        raise ValueError("Choose gold or Nasdaq.")
    d = sig["dir"] if sig else int(b.get("dir") or 0)
    if d not in (1, -1):
        raise ValueError("Choose buy or sell.")
    if b.get("mood") and b["mood"] not in MOODS:
        raise ValueError("Unknown mood.")
    spec = m.specs[sym]
    pnl = float(b["pnl"]) if b.get("pnl") not in (None, "") else None
    if pnl is None and None not in (lots, entry, ex):
        pnl = round((ex - entry) * d / spec["tick_size"] * spec["tick_value"] * lots, 2)
    r = None
    if sig and None not in (entry, ex):
        r = round((ex - entry) * d / sig["risk"], 3)
    elif sig and pnl is not None and lots:
        r = round(pnl / (sig["risk"] / spec["tick_size"] * spec["tick_value"] * lots), 3)
    if r is None and b.get("r") not in (None, ""):
        r = float(b["r"])
    n = db.x("INSERT INTO journal(created,t,symbol,dir,signal_id,account,lots,entry,exit,pnl,r,mood,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", time.time(),
             int(b.get("t") or (sig["t"] if sig else time.time())), sym, d, sid, "real" if b.get("account") == "real" else "demo", lots, entry, ex, pnl, r, b.get("mood"), str(b.get("notes") or "")[:2000])
    return dict(ok=True, n=n, r=r, pnl=pnl)


def rows(db):
    js = db.q("SELECT * FROM journal ORDER BY t DESC, n DESC")
    sg = {x["id"]: x for x in db.signals(ids=list({j["signal_id"] for j in js if j["signal_id"]}))} if js else {}
    for j in js:
        s = sg.get(j["signal_id"])
        j["grade"] = s["grade"] if s else None
        j["system_r"] = s["r"] if s and s["status"] not in ("open", "expired") else None
        j["session"] = S.NAMES[int(S.label([j["t"]])[0])]
        j["day"] = dt.datetime.fromtimestamp(j["t"], ZoneInfo("Asia/Kuala_Lumpur")).strftime("%A")
        j["slip"] = round((j["entry"] - s["entry"]) * s["dir"], 3) if s and j["entry"] else None
    return js


def view(db):
    js = rows(db)
    done = [j for j in js if j["r"] is not None and j["account"] not in PA.ALL]          # your own trades are judged apart from the practice account
    pat = []
    for key, nm in (("session", "Session"), ("grade", "Grade"), ("day", "Day"), ("mood", "Mood")):
        for v in dict.fromkeys(j[key] for j in done if j[key]):
            z = [j["r"] for j in done if j[key] == v]
            pat.append(dict(group=nm, name=v, few=len(z) < FEW, **stats.summary(z)))
    both = [j for j in done if j["system_r"] is not None]
    cmp_ = dict(n=len(both), mine=round(sum(j["r"] for j in both) / len(both), 3), system=round(sum(j["system_r"] for j in both) / len(both), 3)) if both else None
    acc = lambda a: dict(p, account=a, summary=stats.summary([j["r"] for j in js if j["account"] == a and j["r"] is not None][::-1])) if (p := PA.state(db, a)) else None
    return dict(rows=js, practice=[z for z in map(acc, PA.ALL) if z], summary=stats.summary([j["r"] for j in done][::-1]), patterns=pat, compare=cmp_, moods=MOODS, few=FEW)


def track(db, account, symbol):
    js = [j for j in rows(db) if j["account"] == account and j["r"] is not None and (not symbol or j["symbol"] == symbol)][::-1]
    e, eq = 0, []
    for j in js:
        e += j["r"]
        eq.append([j["t"], round(e, 2)])
    c = lambda f: sum(1 for j in js if f(j["r"]))
    return dict(summary=stats.summary([j["r"] for j in js]), counts=dict(win=c(lambda r: r > .05), loss=c(lambda r: r < -.05), breakeven=c(lambda r: abs(r) <= .05), expired=0, open=0), equity=eq,
                by_grade=[], by_session=[], by_symbol=[], since=js[0]["t"] if js else None, until=js[-1]["t"] if js else None)
