"""Pepperstone cTrader prices, view-only. Works on Linux and Windows, straight over the internet.

It signs in to a DEMO account only, refuses a key that has permission to trade, and can send nothing except the reading requests in ASK.
Keys: CTRADER_CLIENT_ID and CTRADER_CLIENT_SECRET in .env. Sign-in: python tools/ctrader_login.py (kept in data/ctrader_token.json).
"""
import itertools, json, os, queue, threading, time
import numpy as np
from ..config import CANDLES, CONTRACT, DATA, GOLD, NAS
from . import store
from .mt5 import Mt5Error, compare, detect

HOST = "wss://demo.ctraderapi.com:5036"                  # the demo address: live accounts cannot be opened here
ASK = dict(app=2100, account=2102, assets=2112, symbols=2114, symbol=2116, trader=2121, spots=2127, bars=2137, accounts=2149, refresh=2173)
SPOT, HEARTBEAT, ERRORS, GONE = 2131, 51, (50, 2142), (2147, 2148, 2164)
TOKEN = DATA / "ctrader_token.json"
MATCHED = CANDLES / "ctrader_matches.json"
STEP = 3 * 86400                                         # one request covers three days of minutes
PRICE = 100000


def ready():
    return bool((os.environ.get("CTRADER_CLIENT_ID") or "").strip() and (os.environ.get("CTRADER_CLIENT_SECRET") or "").strip() and TOKEN.exists())


def save_token(x, now=None):
    d = dict(access=x["accessToken"], refresh=x["refreshToken"], until=int((now or time.time()) + int(x["expiresIn"])))
    tmp = TOKEN.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(d, f)
    os.replace(tmp, TOKEN)
    return d


class Line:
    """One connection. A reader thread keeps the newest prices and hands each answer to whoever asked."""

    def __init__(self, url=HOST):
        from websockets.sync.client import connect
        try:
            self.ws = connect(url, open_timeout=15, max_size=2**25).__enter__()
        except Exception as e:
            raise Mt5Error(f"Could not reach cTrader. Check your internet connection ({type(e).__name__}).") from e
        self.wait, self.ids, self.lock = {}, itertools.count(1), threading.Lock()
        self.spots, self.spread, self.gone = {}, {}, None
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        beat = time.time()
        try:
            while True:
                if time.time() - beat > 9:
                    self.ws.send(json.dumps(dict(payloadType=HEARTBEAT, payload={})))
                    beat = time.time()
                try:
                    m = json.loads(self.ws.recv(timeout=2))
                except TimeoutError:
                    continue
                k, p = int(m.get("payloadType", 0)), m.get("payload") or {}
                if k == SPOT:
                    self._spot(p)
                elif k in GONE:
                    raise ConnectionError(p.get("reason") or "cTrader closed the session")
                elif m.get("clientMsgId") in self.wait:
                    self.wait[m["clientMsgId"]].put((k, p))
        except Exception as e:
            self.gone = str(e) or type(e).__name__
            for q in list(self.wait.values()):
                q.put(None)

    def _spot(self, p):
        """An update may carry only the side that changed, so the other side is remembered."""
        s, now = int(p["symbolId"]), time.time()
        old = self.spots.get(s) or dict(bid=None, ask=None)
        n = dict(t=int(p["timestamp"]) // 1000 if p.get("timestamp") else int(now), bid=int(p["bid"]) / PRICE if p.get("bid") else old["bid"], ask=int(p["ask"]) / PRICE if p.get("ask") else old["ask"])
        self.spots[s] = n
        if n["bid"] and n["ask"] and n["ask"] > n["bid"]:
            a = self.spread.setdefault(s, {}).setdefault(n["t"] // 60, [0.0, 0])
            a[0] += n["ask"] - n["bid"]; a[1] += 1
            if len(self.spread[s]) > 3000:
                for old_minute in sorted(self.spread[s])[:1000]:
                    del self.spread[s][old_minute]

    def ask(self, what, timeout=30, **payload):
        if self.gone:
            raise Mt5Error(f"cTrader is not connected ({self.gone}).")
        i = str(next(self.ids))
        q = self.wait[i] = queue.Queue()
        try:
            with self.lock:
                self.ws.send(json.dumps(dict(clientMsgId=i, payloadType=ASK[what], payload=payload)))
            r = q.get(timeout=timeout)
        except queue.Empty:
            raise Mt5Error("cTrader did not answer in time.") from None
        except Exception as e:
            raise Mt5Error(f"cTrader is not connected ({type(e).__name__}).") from e
        finally:
            self.wait.pop(i, None)
        if r is None:
            raise Mt5Error(f"cTrader is not connected ({self.gone}).")
        if r[0] in ERRORS:
            raise Mt5Error(f"cTrader said no: {r[1].get('description') or r[1].get('errorCode')}")
        return r[1]

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


class CtraderSource:
    name, label, program = "ctrader", "Pepperstone prices", "cTrader"

    def __init__(self, url=HOST):
        self.url, self.line, self.symbols, self.ids, self.account = url, None, {}, {}, {}

    def connect(self):
        if not ready():
            raise Mt5Error("cTrader is not signed in yet. Run: python tools/ctrader_login.py")
        self.line = Line(self.url)
        try:
            return self._sign_in()
        except BaseException:
            self.line.close()
            raise

    def _sign_in(self):
        ask = self.line.ask
        ask("app", clientId=os.environ["CTRADER_CLIENT_ID"].strip(), clientSecret=os.environ["CTRADER_CLIENT_SECRET"].strip())
        tok = json.loads(TOKEN.read_text())
        if tok["until"] - time.time() < 7 * 86400:                       # the old key stops working at once, so the new one is saved first
            tok = save_token(ask("refresh", refreshToken=tok["refresh"]))
        r = ask("accounts", accessToken=tok["access"])
        if r.get("permissionScope", 0) not in (0, "0", "SCOPE_VIEW"):
            raise Mt5Error("This cTrader key is allowed to trade. Plumbline only accepts a view-only key. Sign in again with tools/ctrader_login.py.")
        want = (os.environ.get("CTRADER_ACCOUNT") or "").strip()
        demo = [a for a in r.get("ctidTraderAccount", []) if not a.get("isLive") and (not want or str(a.get("traderLogin")) == want)]
        demo = [a for a in demo if "pepperstone" in str(a.get("brokerTitleShort", "")).lower()] or demo
        if not demo:
            raise Mt5Error("No cTrader demo account was shared with Plumbline. Sign in again and tick your demo account.")
        if len(demo) > 1:
            raise Mt5Error("More than one cTrader demo account was shared. Put its number after CTRADER_ACCOUNT= in the .env file.")
        self.me = int(demo[0]["ctidTraderAccountId"])
        ask("account", ctidTraderAccountId=self.me, accessToken=tok["access"])
        names = {int(a["assetId"]): a["name"] for a in ask("assets", ctidTraderAccountId=self.me).get("asset", [])}
        t = ask("trader", ctidTraderAccountId=self.me)["trader"]
        money = names.get(int(t.get("depositAssetId", 0)), "")
        self.account = dict(server=f"{demo[0].get('brokerTitleShort') or 'cTrader'} demo", demo=True, currency=money)
        if money and money != "USD":
            raise Mt5Error(f"This cTrader demo is in {money}. Plumbline needs one in USD, so that lot sizes are right.")
        lights = {s["symbolName"]: int(s["symbolId"]) for s in ask("symbols", ctidTraderAccountId=self.me).get("symbol", []) if s.get("enabled", True) and s.get("symbolName")}
        self.symbols = detect(list(lights))
        for k in (GOLD, NAS):
            if k not in self.symbols:
                raise Mt5Error(f"Could not find {k} on this cTrader account.")
        self.ids = {k: lights[n] for k, n in self.symbols.items()}
        self.facts = {int(s["symbolId"]): s for s in ask("symbol", ctidTraderAccountId=self.me, symbolId=list(self.ids.values())).get("symbol", [])}
        ask("spots", ctidTraderAccountId=self.me, symbolId=list(self.ids.values()), subscribeToSpotTimestamp=True)
        return self

    def spec(self, sym):
        f = self.facts.get(self.ids[sym])
        if not f or not f.get("lotSize"):
            raise Mt5Error(f"cTrader did not send the lot size of {sym}.")
        lot, dg = int(f["lotSize"]), int(f["digits"])
        d = dict(CONTRACT[sym])
        d.update(contract_size=lot / 100, tick_size=10.0 ** -dg, tick_value=lot / 100 * 10.0 ** -dg, min_lot=int(f["minVolume"]) / lot, lot_step=int(f["stepVolume"]) / lot,
                 digits=dg, verified=True, broker_symbol=self.symbols[sym], note="Read from your cTrader demo account.")
        return d

    def tick(self, sym):
        if self.line.gone:
            raise Mt5Error(f"cTrader is not connected ({self.line.gone}).")
        t = self.line.spots.get(self.ids[sym])
        return dict(t) if t and t["bid"] and t["ask"] else None

    def m1(self, sym, start, end):
        """Closed M1 candles between two UTC times. The spread is known only for minutes watched live."""
        if sym not in self.symbols:
            return None
        i, got, a, end = self.ids[sym], {}, int(start), int(end)
        while a < end:
            b = min(a + STEP, end)
            to = b
            while True:
                t0 = time.time()
                r = self.line.ask("bars", ctidTraderAccountId=self.me, symbolId=i, period=1, fromTimestamp=a * 1000, toTimestamp=to * 1000)
                bars = r.get("trendbar", [])
                for x in bars:
                    got[int(x["utcTimestampInMinutes"]) * 60] = x
                time.sleep(max(0, 0.22 - (time.time() - t0)))            # cTrader allows five history requests a second
                first = min((int(x["utcTimestampInMinutes"]) * 60 for x in bars), default=a)
                if not r.get("hasMore") or first <= a or first >= to:
                    break
                to = first
            a = b
        t = np.array(sorted(k for k in got if start <= k < end and k + 60 <= time.time()), np.int64)
        if not len(t):
            return None
        low = np.array([int(got[k]["low"]) for k in t], float)
        up = lambda n: (low + [int(got[k].get(n, 0)) for k in t]) / PRICE
        dg, sp = int(self.facts[i]["digits"]), self.line.spread.get(i, {})
        seen = lambda k: sp[k // 60][0] / sp[k // 60][1] if k // 60 in sp else np.nan
        f = dict(t=t, o=up("deltaOpen"), h=up("deltaHigh"), l=low / PRICE, c=up("deltaClose"), v=np.array([int(got[k]["volume"]) for k in t], float), sp=np.array([seen(int(k)) for k in t], float))
        for q in "ohlc":
            f[q] = np.round(f[q], dg)
        f["tc"] = f["t"] + 60
        return f


def check(src, sym):
    """Before cTrader minutes join the stored Pepperstone history, both must agree on days that both have. Checked once per symbol."""
    done = json.loads(MATCHED.read_text()) if MATCHED.exists() else {}
    if sym in done or not store.path(sym, "mt5").exists():
        return done.get(sym)
    end = int(store.load_m1(sym, "mt5", start=time.time() - 60 * 86400)["t"][-1:].sum())
    if not end:
        raise Mt5Error(f"The stored {sym} history is more than 60 days old. Bring it up to date before switching to cTrader.")
    old, new = store.load_m1(sym, "mt5", start=end - 7 * 86400), src.m1(sym, end - 7 * 86400, end)
    if new is None:
        raise Mt5Error(f"cTrader sent no {sym} history to compare.")
    x = compare(old, new)
    _, i, j = np.intersect1d(old["t"], new["t"], return_indices=True)
    if len(i):
        x["volume_ratio"] = round(float(np.nanmedian(new["v"][j] / np.maximum(old["v"][i], 1))), 3)
    if not x["ok"]:
        raise Mt5Error(f"cTrader's {sym} prices do not match the stored history, so they were not mixed. {x['text']}")
    done[sym] = x
    MATCHED.write_text(json.dumps(done, indent=1))
    return x


if __name__ == "__main__":
    from dotenv import load_dotenv
    from ..config import ROOT
    load_dotenv(ROOT / ".env")
    try:
        s = CtraderSource().connect()
        print("Connected, view only:", s.account, s.symbols)
        for k in s.symbols:
            x = check(s, k)
            print(k, s.tick(k), {q: s.spec(k)[q] for q in ("contract_size", "min_lot", "lot_step", "digits")} if k in CONTRACT else "", x or "")
    except Mt5Error as e:
        raise SystemExit(str(e))
