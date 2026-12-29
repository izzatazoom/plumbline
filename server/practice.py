"""Plumbline's own practice account. It takes every live setup by itself, on paper, and writes each one in the journal.

No order is ever sent to a broker. Results come from the same trade code as the backtest, on live broker prices, with all costs.
Rules: the owner's risk setting on the current practice balance, never raised to make a trade fit. Entries cannot be edited or deleted.
"""
import math, time
from engine import noise as NO, trade as TR
from engine.config import NAS
from engine.timeutil import NY, to_wall

ACCOUNT, NOISE = "auto", "noise"           # Plumbline's own signals, and the noise-area rule: two balances, two records
ALL = (ACCOUNT, NOISE)
KEY = {ACCOUNT: "practice", NOISE: "practice_noise"}
DONE = ("win", "loss", "breakeven", "closed")


def state(db, account=ACCOUNT):
    p = db.get(KEY[account])
    if not p:
        return None
    rows = db.q("SELECT * FROM journal WHERE account=? ORDER BY n", account)
    done = [j for j in rows if j["r"] is not None]
    return dict(p, balance=round(p["start"] + sum(j["pnl"] or 0 for j in done), 2), trades=len(done),
                open=sum(j["r"] is None and bool(j["lots"]) for j in rows), skipped=sum(not j["lots"] for j in rows))


def begin(db, balance):
    """Starts once, from the balance in Settings. Later changes in Settings do not rewrite its history."""
    for k in KEY.values():
        if not db.get(k):
            db.set(k, dict(start=float(balance), started=time.time()))


def take(db, x, spec, risk_pct, why):
    """A new live setup. Returns the journal row number."""
    have = db.q("SELECT n FROM journal WHERE account=? AND signal_id=?", ACCOUNT, x["id"])
    if have or not db.get("practice"):
        return have[0]["n"] if have else None
    z = TR.size(x["entry"], x["stop"], spec, state(db)["balance"], risk_pct)
    no = ("Not taken: Plumbline was off when it appeared." if x.get("recorded_late") else
          f"Not taken: the smallest lot risks {z['risk_pct']:g}%, more than the {risk_pct:g}% limit." if not z["fits"] else
          "Not taken: the lot is too small to close half at target 1." if x["plan"] == "two" and not z["can_split"] else None)
    return db.x("INSERT INTO journal(created,t,symbol,dir,signal_id,account,lots,entry,exit,pnl,r,mood,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", time.time(), x["t"], x["symbol"], x["dir"],
                x["id"], ACCOUNT, None if no else z["lots"], x["entry"], None, None, None, None, no or f"Why: {why}")


def finish(db, x, spec, status, r, fill, lesson):
    """The setup ended. Returns (profit in $, new balance) when it was a real practice trade."""
    j = next(iter(db.q("SELECT * FROM journal WHERE account=? AND signal_id=?", ACCOUNT, x["id"])), None)
    if not j or not j["lots"] or j["r"] is not None:
        return None
    if status not in DONE:
        db.x("UPDATE journal SET lots=NULL,notes=? WHERE n=?", "Not taken: the price ran away before entry.", j["n"])
        return None
    pnl = round(r * x["risk"] / spec["tick_size"] * spec["tick_value"] * j["lots"], 2)
    db.x("UPDATE journal SET entry=?,pnl=?,r=?,notes=? WHERE n=?", round(float(fill), 5), pnl, round(float(r), 3), f"{j['notes']} Lesson: {lesson}", j["n"])
    return pnl, state(db)["balance"]


# ---------------------------------------------------------------- the noise-area rule on Nasdaq

FRESH = 240            # seconds: an entry seen later than this was missed, and is recorded as missed


def noise(db, m, now, risk_pct, spec):
    """Called when new minutes arrive in New York hours. Books what the rule did, once, from the same code as the past test.

    The rule has no fixed stop. The size is chosen so that a normal full-day move against the trade costs the risk setting.
    """
    p = db.get(KEY[NOISE])
    if not p:
        return
    wall = int(to_wall([int(now)], NY)[0])
    day, minute = wall // 86400, wall % 86400 // 60
    a, b = NO.HOURS[NAS]
    left = db.q("SELECT * FROM journal WHERE account=? AND r IS NULL AND lots IS NOT NULL", NOISE)
    if not left and not a + 30 <= minute < b + 10 and p.get("seen") == day:
        return
    f = m.m1(NAS, start=int(now) - 60 * 86400)
    days = {day} | {int(to_wall([j["t"]], NY)[0]) // 86400 for j in left}
    for d in sorted(days):
        for x in NO.today(NAS, f, d, over=d < day or minute >= b):
            _noise(db, x, now, p, risk_pct, spec)
    if p.get("seen") != day:
        db.set(KEY[NOISE], dict(p, seen=day))


def _noise(db, x, now, p, risk_pct, spec):
    key = f"NOISE-{x['t']}"
    j = next(iter(db.q("SELECT * FROM journal WHERE account=? AND signal_id=?", NOISE, key)), None)
    per_lot = x["unit"] / spec["tick_size"] * spec["tick_value"]
    if not j:
        if x["t"] < p["started"]:
            return
        lots = math.floor(state(db, NOISE)["balance"] * risk_pct / 100 / per_lot / spec["lot_step"] + 1e-9) * spec["lot_step"]
        no = "Not taken: Plumbline was off at that moment." if now - x["t"] > FRESH else "Not taken: the smallest lot is too big for the risk limit." if lots < spec["min_lot"] - 1e-12 else None
        n = db.x("INSERT INTO journal(created,t,symbol,dir,signal_id,account,lots,entry,exit,pnl,r,mood,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", time.time(), x["t"], NAS, x["dir"], key, NOISE,
                 None if no else round(lots, 4), x["entry"], None, None, None, None, no or f"Price left the day's normal range {'upwards' if x['dir'] > 0 else 'downwards'}.")
        j = db.q("SELECT * FROM journal WHERE n=?", n)[0]
    if x["exit"] is None or not j["lots"] or j["r"] is not None:
        return
    pnl = round(x["gain"] / spec["tick_size"] * spec["tick_value"] * j["lots"], 2)
    late = x["exit_t"] % 1800 != 0 or int(to_wall([x["exit_t"]], NY)[0]) % 86400 // 60 >= NO.HOURS[NAS][1]
    db.x("UPDATE journal SET exit=?,pnl=?,r=?,notes=? WHERE n=?", x["exit"], pnl, round(x["gain"] / x["unit"], 3), j["notes"] + (" Closed at the end of the day." if late else " It fell back inside, so it closed."), j["n"])


# ---------------------------------------------------------------- the morning summary

def summary_text(db, since):
    """What both practice accounts did since a moment. None when nothing happened."""
    L = []
    for a, name in ((ACCOUNT, "Plumbline signals"), (NOISE, "Noise area (Nasdaq)")):
        rows = [j for j in db.q("SELECT * FROM journal WHERE account=? AND t>=? ORDER BY t", a, since)]
        s = state(db, a)
        if not rows or not s:
            continue
        done = [j for j in rows if j["r"] is not None]
        made = sum(j["pnl"] for j in done)
        bits = [f"{len(done)} finished ({sum(j['pnl'] > 0 for j in done)} won), {'+' if made >= 0 else '-'}${abs(made):,.2f}"] if done else []
        for n, w in ((sum(j["r"] is None and bool(j["lots"]) for j in rows), "still open"), (sum(not j["lots"] for j in rows), "not taken")):
            if n:
                bits.append(f"{n} {w}")
        L.append(f"{name}: {', '.join(bits)}. Balance ${s['balance']:,.2f} after {s['trades']} trades (began at ${s['start']:,.0f}).")
    return "\n".join(["PRACTICE ACCOUNTS, LAST 24 HOURS", *L, "Practice money only. Unproven."]) if L else None
