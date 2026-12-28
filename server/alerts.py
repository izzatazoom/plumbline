"""Phone alerts in plain words. Practice mode writes to a local file; adding Telegram details to .env makes them real."""
import datetime as dt, json, os, threading, time
from zoneinfo import ZoneInfo
import httpx
from engine import panel as N, trade as TR
from engine.config import CONTRACT, DATA, ROOT

PRACTICE = DATA / "practice_alerts.txt"
RETRY = (15, 45, 60, 120)          # seconds between tries when Telegram could not be reached


def env(k):
    return (os.environ.get(k) or "").strip()


def price(sym, x):
    return f"{x:.{CONTRACT[sym]['digits']}f}"


def clock(t, tz):
    s = dt.datetime.fromtimestamp(t, ZoneInfo(tz))
    return s.strftime("%I:%M %p").lstrip("0")


def moment(t, tz):
    return dt.datetime.fromtimestamp(t, ZoneInfo(tz)).strftime("%a ") + clock(t, tz)


def signal_text(s, why, spec, settings, verdict="Unproven", link=None):
    """Same order as the MT5 order screen: symbol, volume, price, stop loss, take profit."""
    z = TR.size(s["entry"], s["stop"], spec, settings["balance"], settings["risk_pct"])
    p = lambda x: price(s["symbol"], x)
    buy = s["dir"] > 0
    bal = f"${settings['balance']:g}"
    single = s["plan"] == "one" or not z["can_split"]
    tgt = s["entry"] + s["dir"] * 2 * abs(s["entry"] - s["stop"]) if single else s["t2"]
    L = [f"{'BUY' if buy else 'SELL'} {spec['name'].upper()} ({spec.get('broker_symbol', s['symbol'])}) - Grade {s['grade']}",
         f"Lot size: {z['lots']:g}", f"Entry: around {p(s['entry'])}", f"Stop loss: {p(s['stop'])}", f"Take profit: {p(tgt)}",
         f"Risk: ${z['risk_usd']:g} ({z['risk_pct']:g}% of your account)"]
    if not z["fits"]:
        L.append(f"DEMO ONLY: too big for your {bal} account. It would need about ${z['need_balance']:,.0f}")
    if not single:
        L.append(f"At {p(s['t1'])}: close half ({z['half_lots']:g} lots), then move your stop loss to {p(s['entry'])}")
    L += [f"Why: {why[:1].lower() + why[1:]}", f"Skip if price is {'above' if buy else 'below'} {p(s['limit'])}, or after {clock(s['expires'], settings['tz'])}",
          f"Close it yourself by {clock(s['flat'], settings['tz'])} if neither level is hit"]
    if verdict != "Passed":
        L.append("Unproven: this strategy has not passed its test. Practice only.")
    if not z["verified"]:
        L.append("Lot size uses assumed broker rules. Check them in MT5.")
    if link:
        L.append(link)
    return "\n".join(L)


def follow_text(kind, s, spec, settings):
    n = f"{spec['name']} {'buy' if s['dir'] > 0 else 'sell'} from {clock(s['t'], settings['tz'])}"
    e = price(s["symbol"], s["entry"])
    single = s["plan"] == "one" or not TR.size(s["entry"], s["stop"], spec, settings["balance"], settings["risk_pct"])["can_split"]
    return n + "\n" + {
        "t1": f"Target 1 hit: close half, then move your stop loss to {e}. The rest is protected, not risk free." if not single else
              "Price reached target 1. You have one exit, so leave the trade as it is.",
        "win": "Trade finished: target hit", "loss": "Trade finished: stop loss hit",
        "breakeven": "Trade finished: the protected half closed back at entry",
        "closed": "Trade finished: day is ending, close it now", "expired": "Too late, skip this one"}[kind]


def forming_text(sym, d, agree, need, spec):
    return (f"SETUP FORMING (not a signal yet)\n{spec['name']}: {agree} of {need} groups point {'up' if d > 0 else 'down'}. "
            "Wait. A real signal only comes after a candle closes.")


def move_text(x, spec, events, heads, ok, open_dirs, tz):
    """A sudden move and what may be behind it. Nobody can prove the cause, so it says "possible"."""
    up = x["change"] > 0
    L = [f"BIG MOVE: {spec['name'].upper()} {'UP' if up else 'DOWN'} {abs(x['pct']):.1f}% in 15 minutes",
         f"Now {price(x['symbol'], x['price'])}, {'up' if up else 'down'} {price(x['symbol'], abs(x['change']))}. That is {x['times']:.0f} times a normal 15 minutes."]
    if events or heads:
        L.append("Possible reasons, not proven:")
        L += [f"- {e['name']}, scheduled for {clock(e['t'], tz)}" for e in events]
        L += [f"- {h['title']}" + (f" ({h['source']})" if h["source"] else "") + f", {clock(h['t'], tz)}" for h in heads]
    else:
        L.append("No matching news found yet. It can take a few minutes to appear." if ok else "The news feeds could not be read, so the reason is unknown.")
    if (-1 if up else 1) in open_dirs:
        L.append("This is against an open signal. Leave the stop loss where it is; do not move it further away.")
    L.append("This is not a trade signal. Prices and spreads can jump around right after a move like this.")
    return "\n".join(L)


def panel_text(sym, x, rec, spec, tz):
    """The strategy panel has a new majority. Counts, who says what, and how this did in the past."""
    i = len(x["tc"]) - 1
    b, s, asked, way = (int(x["q"][k][i]) for k in ("buy", "sell", "asked", "way"))
    L = [f"STRATEGY VOTE: MOST SAY {'BUY' if way > 0 else 'SELL'} {spec['name'].upper()}",
         f"{b} buy, {s} sell, {asked - b - s} no view. Price {price(sym, x['c'][i])}, {clock(int(x['tc'][i]), tz)}"]
    for f, name in N.FAMILIES.items():
        v = [int(a) for k, a in zip(x["names"], x["votes"]) if N.STRATEGIES[k][0] == f]
        up, dn = v.count(1), v.count(-1)
        if up or dn:
            L.append(f"- {name}: {up} buy, {dn} sell")
    r = rec and rec["trades"]["buy" if way > 0 else "sell"]
    if r and r["n"]:
        lo, hi = r["range"]
        verdict = "It made money" if lo is not None and lo > 0 else "It lost money" if hi is not None and hi < 0 else "No clear edge"
        L.append(f"Past record: {verdict}. Following this {r['n']} times averaged {r['avg']:+.2f}R after costs.")
    L.append("This is an opinion count, not a trade signal, so there is no entry or stop.")
    return "\n".join(L)


class Alerts:
    def __init__(self, db):
        self.db = db

    @property
    def mode(self):
        return "telegram" if env("TELEGRAM_BOT_TOKEN") and env("TELEGRAM_CHAT_ID") else "practice"

    def _telegram(self, text):
        try:
            r = httpx.post(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/sendMessage",
                           json=dict(chat_id=env("TELEGRAM_CHAT_ID"), text=text, disable_web_page_preview=True), timeout=10)
            return int(r.status_code == 200)
        except httpx.HTTPError:
            return 0

    def _again(self, n, text):
        """A short internet drop must not lose an alert. Gives up after about four minutes, before an entry goes stale."""
        for wait in RETRY:
            time.sleep(wait)
            if self._telegram(text):
                self.db.x("UPDATE alerts SET ok=1 WHERE n=?", n)
                return

    def send(self, kind, text, signal_id=None, practice=False):
        ch, ok = ("practice", 1) if practice else (self.mode, 1)
        if ch == "telegram":
            ok = self._telegram(text)
        if ch == "practice" or not ok:
            with open(PRACTICE, "a", encoding="utf8") as f:
                f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} [{kind}]{'' if ok else ' TELEGRAM FAILED, saved here'}\n{text}\n\n")
        n = self.db.x("INSERT INTO alerts(t,kind,signal_id,text,channel,ok) VALUES(?,?,?,?,?,?)", time.time(), kind, signal_id, text, ch, ok)
        if not ok:
            threading.Thread(target=self._again, args=(n, text), daemon=True).start()
        if not practice:
            self.push(kind, text, signal_id)
        return bool(ok)

    # ---- optional web push (needs HTTPS; on iPhone the app must be on the Home Screen)
    def vapid(self):
        p = DATA / "vapid.json"
        if not p.exists():
            import base64
            from cryptography.hazmat.primitives import serialization as z
            from cryptography.hazmat.primitives.asymmetric import ec
            k = ec.generate_private_key(ec.SECP256R1())
            b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()
            p.write_text(json.dumps(dict(private=b(k.private_numbers().private_value.to_bytes(32, "big")),
                                         public=b(k.public_key().public_bytes(z.Encoding.X962, z.PublicFormat.UncompressedPoint)))))
        return json.loads(p.read_text())

    def push(self, kind, text, signal_id):
        subs = self.db.get("push_subs", [])
        if not subs:
            return
        from pywebpush import webpush, WebPushException
        title, _, body = text.partition("\n")
        keep = []
        for s in subs:
            try:
                webpush(s, json.dumps(dict(title=title, body=body, url=f"/?signal={signal_id}" if signal_id else "/")),
                        vapid_private_key=self.vapid()["private"], vapid_claims={"sub": "mailto:plumbline@localhost.invalid"})
                keep.append(s)
            except WebPushException as e:
                if e.response is None or e.response.status_code not in (404, 410):
                    keep.append(s)
        self.db.set("push_subs", keep)
