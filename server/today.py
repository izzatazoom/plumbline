"""The Today page: what matters right now, in one look. It only reads."""
import time
from engine.config import CONTRACT, MARKETS
from . import practice as PA


def headline(status, opened):
    """(title, line under it, tone). One plain sentence about what to do."""
    if status["state"] == "disconnected":
        return "Prices are not connected", ("Plumbline is trying to reach cTrader. Check that the laptop is online." if status.get("via") == "cTrader" else "Open MT5 on your laptop and log in. Plumbline reconnects by itself."), "warn"
    if status["state"] == "delayed":
        return "Prices are late", "Do not act on a signal until they catch up.", "warn"
    if opened:
        x = opened[0]
        n = "1 signal is" if len(opened) == 1 else f"{len(opened)} signals are"
        return f"{n} open", f"{CONTRACT[x['symbol']]['name']} {'buy' if x['dir'] > 0 else 'sell'}, grade {x['grade']}. Unproven, so practice only." if len(opened) == 1 else "Tap one to see its plan. Unproven, so practice only.", "live"
    if status["state"] == "closed":
        return "The market is closed", "Nothing to do. Plumbline starts again by itself when it opens.", "calm"
    return "Nothing to do right now", "Plumbline is watching. It sends a Telegram message when a setup appears.", "calm"


def account(db, a, name, about):
    s = PA.state(db, a)
    if not s:
        return None
    b, line = s["start"], [[int(s["started"]), s["start"]]]
    for j in db.q("SELECT t,pnl FROM journal WHERE account=? AND r IS NOT NULL ORDER BY t,n", a):
        b += j["pnl"] or 0
        line.append([j["t"], round(b, 2)])
    return dict(key=a, name=name, about=about, start=s["start"], balance=s["balance"], trades=s["trades"], open=s["open"], skipped=s["skipped"], line=line)


def view(db, m, status, sessions, news, news_status, now, battery):
    sig = [x for x in db.signals("live", lo=int(now) - 4 * 86400, limit=50)]
    opened = [x for x in sig if x["status"] == "open" and not x.get("recorded_late")]
    title, line, tone = headline(status, opened)
    s = sessions[0] if sessions else None
    recent = db.q("SELECT n,t,symbol,dir,account,lots,pnl,r,notes FROM journal WHERE account IN ('auto','noise') ORDER BY t DESC,n DESC LIMIT 5")
    notes = [f"Laptop is on battery ({battery}%). Plug it in, or alerts can stop."] if battery is not None else []
    if news_status == "failed":
        notes.append("The news calendar could not be loaded. Check it yourself.")
    low = [dict(id=x["id"], t=x["t"], symbol=x["symbol"], dir=x["dir"], grade=x["grade"]) for x in opened]
    return dict(title=title, line=line, tone=tone, open=low, session=s, news=next((e for e in sorted(news, key=lambda e: e["t"]) if now < e["t"] < now + 86400), None), notes=notes, recent=recent, now=int(now),
                accounts=[z for z in (account(db, PA.ACCOUNT, "Plumbline signals", "Every signal you get, gold and Nasdaq"),
                                      account(db, PA.NOISE, "Noise area", "One published rule on Nasdaq, New York hours")) if z])
