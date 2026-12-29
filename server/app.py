"""Plumbline server. Start with: python -m server   (or double-click start.bat)"""
import argparse, asyncio, json, os, secrets, subprocess, sys, threading, time
from pathlib import Path
import numpy as np
from dotenv import load_dotenv
from fastapi import Body, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from engine import explain as X, lessons as L, news, panel as N, pipeline as P, sessions as S, trade as TR
from engine.backtest import rules, stats
from engine.config import ALL_TF, CONTRACT, DATA, MARKETS, REPORTS, ROOT, TF_MIN
from engine.timeutil import NY, to_wall
from . import alerts as A, demo, journal as J, power, today as TD
from .db import DB
from .live import Live, Playback, hours_missed, market_open
from .market import Market
from .replay import Replay

load_dotenv(ROOT / ".env")
DIST = ROOT / "web" / "dist"
DEFAULTS = dict(balance=100.0, risk_pct=1.0, tz="Asia/Kuala_Lumpur", forming=False, grade_b=True, moves=True, panel=True, app_url="", news_min=30)


class Hub:
    def __init__(self):
        self.socks, self.loop = set(), None

    def push(self, msg):
        if self.loop and self.socks:
            asyncio.run_coroutine_threadsafe(self._all(json.dumps(msg, default=float)), self.loop)

    async def _all(self, s):
        for w in list(self.socks):
            try:
                await w.send_text(s)
            except Exception:
                self.socks.discard(w)


def clean(x):
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and (x != x or x in (float("inf"), float("-inf"))):
        return None
    return x


def waiting(f, dec, p, i):
    """Plain reason why there is no signal on this candle."""
    if not f["big"][i]:
        return "The month, week and day charts do not agree on a direction."
    a, n = int(dec["agree"][i]), int(dec["avail"][i])
    way = "up" if f["big"][i] > 0 else "down"
    if dec["raw_grade"][i] == 0:
        return f"Only {a} of {n} counted groups agree with the big direction ({way}). At least three must agree and outnumber the rest."
    if not dec["conf"][i]:
        return f"The 1-hour and 4-hour charts do not confirm the big direction ({way}) yet."
    if dec["major"][i] < 1 or dec["grade"][i] == 0:
        return "A key level is too close, so there is not enough room to reach a target."
    if not dec["shape"][i]:
        return "The sensible stop is too far away for a good trade."
    if not dec["time_ok"][i]:
        return "It is outside the hours when new trades are allowed."
    j = i
    while j > 0 and dec["shape"][j - 1] and dec["dir"][j - 1] == dec["dir"][i]:
        j -= 1
    if i == j:
        return "Another trade was already open."
    return dict(since=int(f["tc"][j]))


def ok(x):
    return JSONResponse(clean(x))


def create(playback=None, speed=60.0, live=True, db=None):
    app = FastAPI(title="Plumbline", docs_url="/api/docs", openapi_url="/api/openapi.json")
    db = db or DB()
    m, hub = Market(), Hub()
    settings = lambda: {**DEFAULTS, **db.get("settings", {})}
    al = A.Alerts(db)
    pb = Playback(m, playback, speed) if playback else None
    eng = Live(m, db, al, hub, settings, pb)
    rp = Replay(m, db)
    app.state.live, app.state.db, app.state.market = eng, db, m
    token = (os.environ.get("APP_PASSWORD") or "").strip()

    # ---- access: this computer is always allowed; other devices need the password from .env
    def allowed(host, cookies):
        return host in ("127.0.0.1", "::1", "testclient") or (token and secrets.compare_digest(cookies.get("pl", ""), token_hash()))

    def token_hash():
        import hashlib
        return hashlib.sha256(("plumbline:" + token).encode()).hexdigest()

    fails = {}

    @app.middleware("http")
    async def gate(req: Request, nxt):
        host = req.client.host if req.client else ""
        proxied = "x-forwarded-for" in req.headers          # behind a tunnel everything looks local, so ask for the password
        if req.url.path.startswith("/api/") and req.url.path != "/api/login" and (not allowed(host, req.cookies) or (proxied and not allowed("", req.cookies))):
            return JSONResponse(dict(detail="login", configured=bool(token)), 401)
        name = req.headers.get("host", "").split(":")[0]
        if req.method == "GET" and not req.url.path.startswith("/api/") and name.endswith(".ts.net") and req.headers.get("x-forwarded-proto") != "https":
            return RedirectResponse(f"https://{name}{req.url.path}", 307)      # phones can only install the app from the secure address
        r = await nxt(req)
        r.headers["X-Frame-Options"] = "SAMEORIGIN"
        r.headers["Referrer-Policy"] = "no-referrer"
        return r

    @app.post("/api/login")
    def login(req: Request, b=Body(...)):
        h = req.client.host
        n, t = fails.get(h, (0, 0))
        if n >= 5 and time.time() - t < 300:
            raise HTTPException(429, "Too many tries. Wait five minutes.")
        if not token or not secrets.compare_digest(str(b.get("password", "")), token):
            fails[h] = (n + 1, time.time())
            raise HTTPException(403, "Wrong password." if token else "Set APP_PASSWORD in the .env file first.")
        fails.pop(h, None)
        r = JSONResponse(dict(ok=True))
        r.set_cookie("pl", token_hash(), max_age=90 * 86400, httponly=True, samesite="lax")
        return r

    @app.on_event("startup")
    async def go():
        hub.loop = asyncio.get_running_loop()
        if live:
            threading.Thread(target=eng.run, daemon=True).start()
            if not pb:
                threading.Thread(target=weekly_loop, daemon=True).start()

    def weekly_loop():
        """Re-test once each weekend while the laptop is on; catches up later if it was off."""
        while True:
            time.sleep(60)
            wk = int((time.time() + 86400) // (7 * 86400))
            w = int(to_wall([int(time.time())], NY)[0])
            if not market_open() and (w // 86400 + 3) % 7 in (5, 6) and db.get("weekly") != wk and (m.result(MARKETS[0]) or {}).get("source") == m.source:
                db.set("weekly", wk)
                log = REPORTS / "change_log.json"
                had = len(json.loads(log.read_text())) if log.exists() else 0
                cmd = [sys.executable, "-m", "engine.weekly", "--source", m.source, "--frozen"]      # never switches by itself: the owner decides
                subprocess.run(cmd, cwd=ROOT, creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
                m.load_presets()
                m.feats.clear()
                demo.check_frozen(db, m)
                for x in (json.loads(log.read_text()) if log.exists() else [])[had:]:
                    if x.get("clearly_better"):
                        eng.alerts.send("idea", idea_text(x))
                if m.source == "mt5" and not db.get("elsewhere"):               # once: the same strategy on other markets
                    low = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
                    cmd = [sys.executable, "-m", "engine.backtest.elsewhere"]
                    if subprocess.run(cmd + ["--fetch"], cwd=ROOT, creationflags=low).returncode == 0 and subprocess.run(cmd, cwd=ROOT, creationflags=low).returncode == 0:
                        from engine.backtest.elsewhere import message
                        db.set("elsewhere", True)
                        eng.alerts.send("idea", message(json.loads((REPORTS / "elsewhere.json").read_text())))

    broken = lambda s: demo.health(db, m)[s]["broken"]

    def verdict(s):
        r = m.result(s)
        v = r["verdict"] if r and r["version"] == m.presets[s].version() else "Not tested"
        return "Unproven" if broken(s) else v

    # ---------------------------------------------------------------- state
    @app.get("/api/state")
    def state():
        st = eng.status()
        now = st["now"]
        until = int(now) if pb else None
        out = dict(status=st, settings=settings(), session=S.NAMES[int(S.label([now])[0])], markets={}, tz_day=None)
        for s in MARKETS:
            p, c = m.presets[s], m.candles(s, "D1", until)
            day_o = float(c["c"][-2]) if len(c["c"]) > 1 else None
            tick = eng.last_tick.get(s)
            last = tick["bid"] if tick else float(c["c"][-1])
            out["markets"][s] = dict(name=CONTRACT[s]["name"], price=last, ask=tick["ask"] if tick else None, prev_close=day_o, tf=p.tf, verdict=verdict(s), proven=verdict(s) == "Passed",
                                     counted=p.counted, plan=p.plan, version=p.version(), data_end=until or m.last_time(s), spec=m.specs[s])
        return ok(out)

    def sig_public(x):
        z = settings()
        spec = m.specs[x["symbol"]]
        x["size"] = TR.size(x["entry"], x["stop"], spec, z["balance"], z["risk_pct"])
        x["single"] = x["plan"] == "one" or not x["size"]["can_split"]
        x["tp"] = x["entry"] + x["dir"] * 2 * abs(x["entry"] - x["stop"]) if x["single"] else x["t2"]
        x["proven"] = verdict(x["symbol"]) == "Passed"
        return x

    @app.get("/api/now")
    def now_card(symbol: str, at: int | None = None):
        """What the corner panel and signal card need: current votes, direction and any live signal."""
        t = at or (eng.now() if pb else m.last_time(symbol))
        t = min(int(t), m.last_time(symbol)) if not pb else int(t)
        f, dec, p, i = m.at(symbol, t)
        d = int(dec["dir"][i])
        kinds = [eng.kind] if at is None else ["backtest"]
        act = [x for x in db.signals(kinds, symbol, lo=t - 2 * 86400, hi=t) if x["status"] == "open" or (x["exit_t"] or 0) > t]
        ex = X.build(f, dec, p, i, dict(dir=d or 1, stop=float(f["low10"][i]), t=int(f["tc"][i])))
        ex.pop("drawings"); ex.pop("wrong_if")
        rows, ns = (news.live() if not pb and at is None else ([], "past"))
        nxt = next((e for e in (rows or news.history()) if e["t"] > t), None) if (rows or at or pb) else None
        paused = bool(news.paused([t], m.ev, p.news_min)[0])
        return ok(dict(t=int(f["tc"][i]), dir=d, grade=P.GRADES[int(dec["grade"][i])], view=ex, active=[sig_public(x) for x in act[:1]], next_news=nxt, paused=paused, news_status=ns, waiting=waiting(f, dec, p, i)))

    # ---------------------------------------------------------------- chart
    @app.get("/api/candles")
    def candles(symbol: str, tf: str, before: int | None = None, after: int | None = None, limit: int = 1500):
        if symbol not in MARKETS or tf not in ALL_TF:
            raise HTTPException(404)
        return ok(m.page(symbol, tf, before, after, min(limit, 10000), int(eng.now()) if pb else None))

    @app.get("/api/curves")
    def curves(symbol: str, tf: str, lo: int, hi: int):
        if tf not in ("M5", "M15", "M30", "H1"):
            return ok(dict(t=[], ema20=[], ema50=[], vwap=[]))
        return ok(m.curves(symbol, tf, max(lo, hi - 200 * 86400), hi))

    @app.get("/api/levels")
    def levels(symbol: str, t: int | None = None):
        f, dec, p, i = m.at(symbol, t or m.last_time(symbol))
        return ok(X.levels(f, i))

    @app.get("/api/sessions")
    def sess(lo: int, hi: int):
        """Session blocks between two times, for shading."""
        g = np.arange(lo // 1800 * 1800, min(hi, lo + 120 * 86400) + 1800, 1800)
        k = S.label(g)
        cut = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
        e = np.r_[cut[1:], len(g)] - 1
        return ok([dict(s=int(k[a]), a=int(g[a]), b=int(g[b]) + 1800) for a, b in zip(cut, e) if k[a] >= 0])

    # ---------------------------------------------------------------- signals
    @app.get("/api/signals")
    def signals(symbol: str | None = None, kind: str = "backtest", lo: int = 0, hi: int = 2**60, unseen: int | None = None, limit: int = 300):
        hi = min(hi, int(eng.now()) - 3 * 86400) if pb and kind == "backtest" else hi       # playback must not show its own future
        return ok([sig_public(x) for x in db.signals(kind.split(","), symbol, lo, hi, unseen, min(limit, 5000))])

    @app.get("/api/signal/{sid}")
    def signal(sid: str, kind: str | None = None):
        rows = db.signals(kind, ids=[sid])
        if not rows:
            raise HTTPException(404, "That signal was not found.")
        x = sorted(rows, key=lambda r: ("live", "practice", "backtest").index(r["kind"]) if r["kind"] in ("live", "practice", "backtest") else 9)[0]
        x["explain"] = m.explain(x)
        x["similar"] = similar(x)
        if x["result"] == "loss":
            x["review"] = X.loss_review(x, m.m1(x["symbol"], x["t"] - 3600, x["exit_t"] + 3 * 3600))
        return ok(sig_public(x))

    def similar(x):
        """How setups like this one did on data the tuning never saw, widening the match until there are enough."""
        pool = [y for y in db.signals("backtest", x["symbol"], unseen=1) if y["status"] not in ("open", "expired") and y["t"] < x["t"] or False]
        note = "earlier trades from the locked test"
        if len(pool) < 20:
            pool = [y for y in db.signals("backtest", x["symbol"], unseen=1) if y["status"] not in ("open", "expired") and y["id"] != x["id"]]
            note = "all trades from the locked test"
        d = "buy" if x["dir"] > 0 else "sell"
        S_ = S.NAMES[x["session"]]
        for why, test in ((f"grade {x['grade']} {d}s in {S_}", lambda y: y["grade"] == x["grade"] and y["dir"] == x["dir"] and y["session"] == x["session"]),
                          (f"grade {x['grade']} {d}s", lambda y: y["grade"] == x["grade"] and y["dir"] == x["dir"]),
                          (f"all {d}s", lambda y: y["dir"] == x["dir"]), ("all signals", lambda y: True)):
            z = [y["r"] for y in pool if test(y)]
            if len(z) >= 20:
                break
        return dict(what=why, basis=note, few=len(z) < 30, **stats.summary(z[::-1]))

    # ---------------------------------------------------------------- results
    @app.get("/api/track")
    def track(kind: str = "backtest", symbol: str | None = None):
        if kind in ("journal-real", "journal-demo", "journal-auto", "journal-noise"):
            return ok(J.track(db, kind.split("-")[1], symbol))
        rows = db.signals(kind, symbol, unseen=1 if kind == "backtest" else None)[::-1]
        done = [x for x in rows if x["status"] not in ("open", "expired")]
        cnt = {k: sum(x["result"] == k for x in rows) for k in ("win", "loss", "breakeven", "expired", "open")}
        r = [x["r"] for x in done]
        eq = np.cumsum(r).round(2).tolist() if r else []
        by = lambda f: [dict(name=k, **stats.summary([x["r"] for x in done if f(x) == k])) for k in dict.fromkeys(f(x) for x in done)]
        return ok(dict(summary=stats.summary(r), counts=cnt, equity=[[x["t"], e] for x, e in zip(done, eq)], by_grade=sorted(by(lambda x: x["grade"]), key=lambda z: ["A+", "A", "B"].index(z["name"])),
                       by_session=by(lambda x: S.NAMES[x["session"]]), by_symbol=by(lambda x: CONTRACT[x["symbol"]]["name"]),
                       since=done[0]["t"] if done else None, until=done[-1]["t"] if done else None))

    @app.get("/api/panel")
    def panel(symbol: str):
        """What each published strategy says now, the count, and how following the count did in the past."""
        if symbol not in MARKETS:
            raise HTTPException(404, "Unknown market.")
        x = m.panel(symbol, int(eng.now()) if pb else None)
        q, i = x["q"], len(x["tc"]) - 1
        rows = [dict(key=k, name=N.STRATEGIES[k][1], by=N.STRATEGIES[k][2], rule=N.STRATEGIES[k][3], family=N.STRATEGIES[k][0], vote=int(v)) for k, v in zip(x["names"], x["votes"])]
        day = np.searchsorted(x["tc"], x["tc"] + 86400)
        past = [dict(t=int(x["tc"][j]), way=int(q["way"][j]), buy=int(q["buy"][j]), sell=int(q["sell"][j]),
                     day=float(100 * (x["c"][day[j]] / x["c"][j] - 1)) if day[j] <= i else None) for j in x["new"][-12:][::-1]]
        return ok(dict(t=int(x["tc"][i]), way=int(q["way"][i]), buy=int(q["buy"][i]), sell=int(q["sell"][i]), asked=int(q["asked"][i]), families=N.FAMILIES, rows=rows, recent=past, record=m.panel_record(symbol)))

    @app.get("/api/lessons")
    def lessons(symbol: str):
        """What past and live setups show, and a plain review of each finished live one."""
        past, live_ = db.signals("backtest", symbol), db.signals("practice" if pb else "live", symbol)
        if pb:
            past = [x for x in past if x["t"] < eng.now() - 3 * 86400]
        for z in (past, live_):
            for x, w in zip(z, m.panel_way(symbol, [x["t"] for x in z])):
                x["panel"] = w
        done = [x for x in live_ if x["status"] != "open"]
        rows = [dict(id=x["id"], kind=x["kind"], t=x["t"], dir=x["dir"], grade=x["grade"], r=x["r"] if x["status"] != "expired" else None, status=x["status"], late=bool(x.get("recorded_late")),
                     text=L.review(x, m.m1(symbol, x["t"] - 3600, x["exit_t"] + 3 * 3600) if x["exit_t"] else None, X.loss_review)) for x in done[:60]]
        ok_ = [x for x in past if L.DONE(x)]
        el = REPORTS / "elsewhere.json"
        el = json.loads(el.read_text())["groups"].get(symbol) if el.exists() else None
        return ok(dict(grades={g: stats.summary([x["r"] for x in ok_ if x["grade"] == g]) for g in ("A+", "A", "B")}, past=len(ok_), since=min((x["t"] for x in ok_), default=None),
                       live=sum(L.DONE(x) for x in live_), open=sum(x["status"] == "open" for x in live_), patterns=L.study(past, live_), reviews=rows, need_live=L.LIVE_EACH, elsewhere=el))

    @app.get("/api/backtest")
    def backtest():
        out = {}
        for s in MARKETS:
            r = m.result(s)
            if r:
                out[s] = {k: v for k, v in r.items() if k not in ("trades", "oos")}
        q = {s: json.loads((ROOT / f"data/candles/{s}_quality.json").read_text()) for s in MARKETS if (ROOT / f"data/candles/{s}_quality.json").exists()}
        log = REPORTS / "change_log.json"
        return ok(dict(markets=out, rules=[dict(key=a, name=b, text=c) for a, b, c in rules.TEXT], quality=q, label=m.result_label(), news_note=news.COVERAGE,
                       changes=json.loads(log.read_text()) if log.exists() else []))

    @app.get("/api/report", response_class=HTMLResponse)
    def report_html():
        p = REPORTS / "backtest_report.html"
        return p.read_text(encoding="utf8") if p.exists() else "<p>No report yet. Run backtest.bat first.</p>"

    # ---------------------------------------------------------------- game plan
    @app.get("/api/plan")
    def plan(symbol: str, at: int | None = None):
        t = at or (eng.now() if pb else (time.time() if eng.src else m.last_time(symbol)))
        t = int(t)
        f, dec, p, i = m.at(symbol, min(t, m.last_time(symbol)))
        nx = next_sessions(t)
        rows, ns = news.live() if at is None and not pb else ([e for e in news.history() if t < e["t"] < t + 86400], "past")
        lv = X.levels(f, i)[:8]
        d = int(f["big"][i])
        up = d > 0
        cl = float(f["c"][i])
        below, above = [x for x in lv if x["price"] < cl], [x for x in lv if x["price"] >= cl]
        watch = []
        if d:
            a = min(below if up else above, key=lambda x: x["dist"], default=None)
            b = min(above if up else below, key=lambda x: x["dist"], default=None)
            if a:
                watch.append(f"A dip to {low(a['name'])} ({a['price']:,.2f}) that closes back {'above' if up else 'below'} it. That is the {'buy' if up else 'sell'} area to watch." if up else
                             f"A rise to {low(a['name'])} ({a['price']:,.2f}) that closes back below it. That is the sell area to watch.")
            if b:
                watch.append(f"{b['name']} ({b['price']:,.2f}) is in the way. Expect price to slow down there.")
            watch.append(f"Only {'buys' if up else 'sells'} are allowed while the big direction is {'up' if up else 'down'}.")
        else:
            watch.append("Month, week and day disagree. No signals until they line up.")
        exp = float(np.nanmedian(f["h"][-0 or 0:][i - 200:i] - f["l"][i - 200:i])) if i > 200 else None
        return ok(dict(t=int(f["tc"][i]), big={k: int(v[i]) for k, v in f["dirs"].items()}, big_dir=d, regime=P.REGIMES[int(f["regime"][i])], levels=sorted(lv, key=lambda x: -x["price"]), price=cl,
                       sessions=nx, news=[e for e in rows if t - 3600 < e["t"] < t + 86400], news_status=ns, news_min=p.news_min, watch=watch, tf=p.tf))

    def low(s):
        return s if s.split()[0] in ("Asia", "London", "New") else s[0].lower() + s[1:]

    def next_sessions(t):
        g = np.arange(t // 300 * 300, t + 5 * 86400, 300)
        k = S.label(g)
        out = []
        for s in (S.ASIA, S.LONDON, S.NEWYORK):
            on = np.flatnonzero(k == s)
            if not len(on):
                continue
            a = int(on[0])
            stop = np.flatnonzero(k[a:] != s)
            out.append(dict(name=S.NAMES[s], open=bool(a == 0), start=int(g[a]), end=int(g[a + stop[0]]) if len(stop) else int(g[-1])))
        return sorted(out, key=lambda x: (not x["open"], x["start"]))

    # ---------------------------------------------------------------- replay
    @app.post("/api/replay")
    def replay_start(b=Body(default={})):
        try:
            return ok(rp.start(b.get("symbol"), b.get("day")))
        except (ValueError, IndexError) as e:
            raise HTTPException(400, str(e) or "No prices for that day.")

    @app.post("/api/replay/{rid}/step")
    def replay_step(rid: str):
        if rid not in rp.s:
            raise HTTPException(404, "This replay has ended. Start a new one.")
        return ok(rp.step(rid))

    @app.post("/api/replay/{rid}/answer")
    def replay_answer(rid: str, b=Body(...)):
        if rid not in rp.s:
            raise HTTPException(404, "This replay has ended. Start a new one.")
        return ok(rp.answer(rid, int(b["choice"])))

    @app.get("/api/replay/progress")
    def replay_progress():
        return ok(rp.progress())

    @app.get("/api/today")
    def today():
        t = int(eng.now())
        rows, ns = news.live() if not pb else (news.history(), "past")
        return ok(TD.view(db, m, eng.status(), next_sessions(t), rows, ns, t, power.battery() if live else None))

    # ---------------------------------------------------------------- journal
    @app.get("/api/journal")
    def journal():
        return ok(J.view(db))

    @app.post("/api/journal")
    def journal_add(b=Body(...)):
        try:
            return ok(J.add(db, m, b))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.delete("/api/journal/{n}")
    def journal_del(n: int):
        if db.q("SELECT 1 FROM journal WHERE n=? AND account IN ('auto','noise')", n):
            raise HTTPException(400, "Practice account trades are never deleted.")
        db.x("DELETE FROM journal WHERE n=?", n)
        return ok(dict(ok=True))

    # ---------------------------------------------------------------- settings, news, drawings, alerts, demo
    @app.post("/api/settings")
    def set_settings(b=Body(...)):
        z = settings()
        if "balance" in b:
            z["balance"] = min(max(float(b["balance"]), 1), 1e8)
        if "risk_pct" in b:
            z["risk_pct"] = min(max(float(b["risk_pct"]), 0.1), 1.0)      # 1% is the ceiling, on purpose
        for k in ("forming", "grade_b", "moves", "panel"):
            if k in b:
                z[k] = bool(b[k])
        for k in ("app_url", "tz"):
            if k in b:
                z[k] = str(b[k])[:200]
        db.set("settings", z)
        return ok(z)

    @app.get("/api/news")
    def get_news():
        rows, st = news.live()
        return ok(dict(rows=rows, status=st, manual=news.manual(), note=news.COVERAGE))

    @app.post("/api/news")
    def post_news(b=Body(...)):
        news.set_manual(b["rows"])
        eng.news_at = 0
        return get_news()

    @app.get("/api/drawings")
    def get_draw(symbol: str):
        return ok(db.get(f"draw:{symbol}", []))

    @app.post("/api/drawings")
    def set_draw(symbol: str, b=Body(...)):
        db.set(f"draw:{symbol}", b[:300])
        return ok(dict(ok=True))

    @app.get("/api/alerts")
    def get_alerts():
        return ok(dict(mode=al.mode, rows=db.q("SELECT * FROM alerts ORDER BY n DESC LIMIT 60")))

    @app.post("/api/alerts/test")
    def test_alert():
        return ok(dict(ok=al.send("test", "Test message from Plumbline.\nIf you can read this on your phone, alerts work."), mode=al.mode))

    @app.get("/api/push/key")
    def push_key():
        return ok(dict(key=al.vapid()["public"]))

    @app.post("/api/push/subscribe")
    def push_sub(b=Body(...)):
        s = [x for x in db.get("push_subs", []) if x.get("endpoint") != b.get("endpoint")]
        db.set("push_subs", (s + [b])[-10:])
        return ok(dict(ok=True))

    @app.get("/api/demo")
    def demo_state():
        demo.check_frozen(db, m)
        return ok(dict(report=demo.report(db, m, settings()), needed=demo.needed(m), health=demo.health(db, m), account=getattr(eng.src, "account", None),
                       expiry=db.get("demo_expiry")))

    @app.post("/api/demo/start")
    def demo_start():
        if not eng.src:
            raise HTTPException(400, "Live prices are not connected yet.")
        return ok(demo.start(db, m))

    @app.post("/api/demo/expiry")
    def demo_expiry(b=Body(...)):
        db.set("demo_expiry", b.get("date"))
        return ok(dict(ok=True))

    @app.websocket("/ws")
    async def ws(w: WebSocket):
        host = w.client.host if w.client else ""
        origin = w.headers.get("origin", "")
        if origin and origin.split("://")[-1] != w.headers.get("host") and not origin.startswith("http://localhost:"):
            await w.close(4403); return
        if not allowed(host, w.cookies) or ("x-forwarded-for" in w.headers and not allowed("", w.cookies)):
            await w.close(4401); return
        await w.accept()
        hub.socks.add(w)
        try:
            while True:
                await w.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            hub.socks.discard(w)

    if DIST.exists():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            p = (DIST / path).resolve()
            if path and p.is_file() and p.is_relative_to(DIST.resolve()):
                return FileResponse(p, headers={"Cache-Control": "no-cache"} if path in ("sw.js", "index.html") else {})
            return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
    return app


def idea_text(x):
    a, b = x["current"], x["new"]
    f = lambda z: f"{z.get('avg') or 0:+.2f}R a trade over {z['n']} trades"
    return (f"IDEA TO CHECK: {CONTRACT[x['symbol']]['name']}\nA new version did better on the newest 26 weeks.\nNow: {f(a)}\nNew: {f(b)}\n"
            "Nothing was changed. It would start as Unproven. Nothing switches until you approve it.")


def import_backtest(m, db):
    """Put the frozen strategy's history in the database so the chart, replay and track record can show it."""
    for s in MARKETS:
        key = f"{m.source}:{m.presets[s].version()}:{m.last_time(s)}"
        r = m.result(s)
        if db.get(f"imported:{s}") == key:
            continue
        sig = m.full_run(s)
        lock = r["lock"] if r else m.last_time(s)
        db.replace_backtest(sig, m.source, lock)
        db.set(f"imported:{s}", key)
        print(f"{s}: {len(sig)} past signals loaded", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--lan", action="store_true", help="also allow your phones on the same Wi-Fi (password required)")
    ap.add_argument("--playback", help="practice: replay past prices as if live, e.g. 2026-10-05T07:00")
    ap.add_argument("--speed", type=float, default=60)
    ap.add_argument("--try-copy", metavar="FILE", help="for the test tools: a separate database, no live prices and no alerts")
    z = ap.parse_args()
    if z.lan and not (os.environ.get("APP_PASSWORD") or "").strip():
        sys.exit("Set APP_PASSWORD in the .env file before allowing other devices.")
    import socket
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", z.port)) == 0:
            print("Plumbline is already running in another window. This one will close.", flush=True)
            sys.exit(3)
    import uvicorn
    pb = int(np.datetime64(z.playback, "s").astype(np.int64)) if z.playback else None
    db = DB(z.try_copy) if z.try_copy else DB(DATA / "practice.db") if pb else DB()
    app = create(pb, z.speed, live=not z.try_copy, db=db)
    import_backtest(app.state.market, db)
    print(f"\n  Plumbline is running: http://localhost:{z.port}\n", flush=True)
    uvicorn.run(app, host="0.0.0.0" if z.lan else "127.0.0.1", port=z.port, log_level="warning")
