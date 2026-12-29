"""The always-on loop: reads prices, runs the engine when a candle closes, follows open signals, sends alerts."""
import asyncio, sys, threading, time, traceback
import numpy as np
from engine import explain as X, headlines, lessons, moves, news, pipeline as P, sessions as S, trade as TR
from engine.config import ALL_TF, MARKETS, NAS, TF_MIN
from engine.data import ctrader, related, store
from engine.timeutil import to_wall
from engine.data.mt5 import Mt5Source, Mt5Error, sync
from . import alerts as A, power, practice as PA

def price_source():
    """cTrader once it is signed in, otherwise MT5. Linux has only cTrader. Both are Pepperstone prices and share one stored history."""
    return ctrader.CtraderSource() if ctrader.ready() or sys.platform != "win32" else Mt5Source()


GRACE = 3          # seconds to let the broker finish writing the closed candle


def market_open(t=None):
    """Gold and Nasdaq CFDs: Sunday 18:00 to Friday 17:00 New York, with a break 17:00-18:00."""
    from engine.timeutil import NY, to_wall
    w = int(to_wall([int(t or time.time())], NY)[0])
    m, d = (w % 86400) // 60, (w // 86400 + 3) % 7
    if d == 5 or (d == 4 and m >= 1020) or (d == 6 and m < 1080):
        return False
    return not (1020 <= m < 1080)


class Playback:
    """Feeds past prices as if they were live, to test the whole live path. Everything it makes is tagged as practice."""
    name, label = "playback", "Practice playback of past prices"

    def __init__(self, market, start, speed=60.0, days=5):
        self.f = {s: market.m1(s, start - 86400, start + days * 86400) for s in MARKETS}
        self.start, self.speed, self.t0 = start, speed, time.time()

    def now(self):
        return self.start + (time.time() - self.t0) * self.speed

    def tick(self, sym):
        f = self.f[sym]
        k = int(np.searchsorted(f["t"], self.now(), side="right")) - 1
        if k < 0:
            return None
        part = min(0.999, (self.now() - f["t"][k]) / 60)
        px = [f["o"][k], f["l"][k], f["h"][k], f["c"][k]] if f["c"][k] >= f["o"][k] else [f["o"][k], f["h"][k], f["l"][k], f["c"][k]]
        bid = float(px[int(part * 4)])
        sp = f["sp"][k]
        return dict(t=int(min(self.now(), f["t"][k] + 59)), bid=bid, ask=bid + (0 if sp != sp else float(sp)))

    def minutes(self, sym, since):
        f = self.f[sym]
        a, b = np.searchsorted(f["tc"], [since, self.now()], side="right")
        return {q: x[a:b] for q, x in f.items()}


class Live:
    def __init__(self, market, db, alerts, hub, settings, playback=None):
        self.m, self.db, self.alerts, self.hub, self.settings = market, db, alerts, hub, settings
        self.playback = playback
        self.src, self.error, self.stop = None, None, False
        self.last_try = 0.0
        self.seen, self.forming, self.last_tick = {}, {}, {}
        self.kind = "practice" if playback else "live"
        self.news_status, self.news_rows, self.news_at = "unknown", [], 0
        self.data_alerted = False
        self.follow_at = 0
        self.moved = {}
        self.usd_at, self.daily_at, self.care_at, self.on_battery, self.last_up = 0, 0, 0, False, None

    def now(self):
        return self.playback.now() if self.playback else time.time()

    def status(self):
        now = self.now()
        opened = market_open(now)
        tick = max((t["t"] for t in self.last_tick.values()), default=0)
        if self.playback:
            st = "playback"
        elif not self.src:
            st = "disconnected"
        elif not opened:
            st = "closed"
        elif now - tick > 180:
            st = "delayed"
        else:
            st = "live"
        return dict(state=st, error=self.error, market_open=opened, last_tick=tick, now=int(now), source=self.m.source, label=(self.playback.label if self.playback else self.m.label),
                    via=price_source().program, news=self.news_status, alerts=self.alerts.mode, kind=self.kind)

    # ---- main loop (one thread, so MT5 is only ever used from here)
    def run(self):
        while not self.stop:
            try:
                self.step()
            except Mt5Error as e:
                self._lost(str(e))
            except Exception as e:                       # never let one bad read stop the engine
                traceback.print_exc()
                self._lost(f"Unexpected problem: {e}")
                time.sleep(2)
            time.sleep(0.5 if (self.src or self.playback) else 2)

    def _lost(self, why):
        self.error = why
        if self.src and not self.data_alerted and market_open():
            self.data_alerted = True
            self.alerts.send("data", f"PRICES STOPPED\n{why}\nThe engine keeps trying to reconnect. Do not act on old signals.")
        if self.src and hasattr(self.src, "line"):
            self.src.line.close()
        self.src = None

    def step(self):
        if self.playback:
            self._cycle(self.playback)
            return
        if not self.src:
            if time.time() - self.last_try < 20:
                return
            self.last_try = time.time()
            src = price_source().connect()               # raises Mt5Error when prices are not available
            for s in src.symbols:
                if src.name == "ctrader":
                    ctrader.check(src, s)                # never mix two price sources that disagree
                sync(src, s)
            for s in MARKETS:
                self.m.specs[s] = src.spec(s)
            self.m.source = "mt5"
            self.m.frames.clear(); self.m.feats.clear(); self.m.tail.clear(); self.m.costs.clear()
            self.src, self.error = src, None
            PA.begin(self.db, self.settings()["balance"])
            if self.data_alerted:
                self.alerts.send("data", "PRICES ARE BACK\nThe engine is running again.")
                self.data_alerted = False
        self._cycle(self.src)

    def _cycle(self, src):
        now = self.now()
        if not self.playback:
            self._care(src, now)
            self.db.x("INSERT OR IGNORE INTO uptime VALUES(?)", int(now // 60))
            if time.time() - self.news_at > 1800:
                self.news_at = time.time()
                self.news_rows, self.news_status = news.live()
                self.m.ev = np.unique(np.concatenate([news.times(), np.array([r["t"] for r in self.news_rows], np.int64)]))
        for s in MARKETS:
            t = src.tick(s)
            if t and t != self.last_tick.get(s):
                self.last_tick[s] = t
                self.hub.push(dict(type="tick", symbol=s, **t))
            last = self.m.last_time(s)
            if self.playback and s not in self.seen:
                last = int(self.playback.start)
                self.seen[s] = last
            if now // 60 * 60 > (self.seen[s] if self.playback else last) and now % 60 >= (0 if self.playback else GRACE):
                since = self.seen[s] if self.playback else last
                new = src.minutes(s, since) if self.playback else src.m1(s, last - 120, now)
                if new is not None and len(new["t"]):
                    self._candles(s, new, since)
                    self._sudden(s)
        self._follow()

    def _care(self, src, now):
        """Keep the outside data fresh and tell the owner when the laptop itself is the problem."""
        if now // 60 != self.usd_at and now % 60 >= GRACE and "USDX" in getattr(src, "symbols", {}):
            self.usd_at = now // 60
            new = src.m1("USDX", self.m.last_time("USDX") - 120, now)
            if new is not None and len(new["t"]):
                self.m.add_minutes("USDX", new)
        if now > self.daily_at:
            self.daily_at = now + 3 * 3600
            threading.Thread(target=self._daily, daemon=True).start()
        if now - self.care_at < 20:
            return
        self.care_at = now
        tz = self.settings()["tz"]
        if self.last_up is None:
            self.last_up = (self.db.q("SELECT MAX(minute) m FROM uptime")[0]["m"] or now // 60) * 60
        if now - self.last_up > 900:
            lost = hours_missed(self.db, self.last_up + 60, now)["missed_hours"]
            if lost >= 0.25:
                self.alerts.send("laptop", f"BACK ON\nPlumbline was off from {A.moment(self.last_up, tz)} to {A.moment(now, tz)}, so it missed {lost:g} market hours. "
                                 "Any setup found late is recorded but not sent, because its entry has passed.")
        self.last_up = now
        self._morning(now, tz)
        left = power.battery()
        if left is not None and not self.on_battery and market_open(now):
            self.alerts.send("laptop", f"LAPTOP IS ON BATTERY ({left}%)\nPlug it in. The laptop can go to sleep on battery, and then prices and alerts stop.")
        self.on_battery = left is not None and (self.on_battery or market_open(now))

    def _daily(self):
        """Yields, Apple and Nvidia closes, and one safe copy of the database a day."""
        try:
            if related.refresh_daily():
                self.daily_at = min(self.daily_at, time.time() + 900)          # some failed: try again soon
            day = time.strftime("%Y-%m-%d")
            if self.db.get("backup_day") != day:
                self.db.backup()
                self.db.set("backup_day", day)
        except Exception:
            traceback.print_exc()

    def _sudden(self, s):
        """Warn about a sudden move. The news lookup runs on its own thread, so slow websites never hold up prices."""
        now = self.now()
        if not self.settings().get("moves"):
            return
        end = self.seen[s]
        if now - end > 120 + (60 * self.playback.speed if self.playback else 0):
            return
        x = moves.check(s, self.m.m1(s, start=end - moves.BACK - 86400, end=end), self.moved.get(s))
        if not x:
            return
        self.moved[s] = x
        job = threading.Thread(target=self._tell_move, args=(s, x), daemon=True)
        job.start()
        return job

    def _tell_move(self, s, x):
        try:
            rows = self.news_rows if not self.playback else news.history()
            ev = [e for e in rows if x["t"] - 45 * 60 <= e["t"] <= x["t"]]
            heads, ok = ([], True) if self.playback else headlines.recent(s)      # past headlines are not available in practice
            dirs = {q["dir"] for q in self.db.signals(self.kind, s, lo=x["t"] - 3 * 86400) if q["status"] == "open"}
            self.alerts.send("move", A.move_text(x, self.m.specs[s], ev, heads, ok, dirs, self.settings()["tz"]), practice=bool(self.playback))
        except Exception:
            traceback.print_exc()

    def _candles(self, s, new, since):
        """New closed minutes arrived. Run the engine once for each entry candle that closed."""
        if not self.playback:
            self.m.add_minutes(s, new)
        tf = TF_MIN[self.m.presets[s].tf] * 60
        end = int(new["tc"][-1])
        self.seen[s] = end
        self.hub.push(dict(type="minute", symbol=s, t=end))
        first = (since // tf + 1) * tf
        for c in range(first, end + 1, tf):
            self.on_close(s, c)
        if s == NAS:
            self._noise()
        half = end // 1800 * 1800
        if half > since:
            self._panel(s, half)

    def _panel(self, s, t):
        """Tell the owner when a new majority of the strategy panel appears. It never touches signals."""
        if not self.settings().get("panel") or self.now() - t > 120 + (60 * self.playback.speed if self.playback else 0):
            return
        try:
            x = self.m.panel(s, t)
            i = len(x["tc"]) - 1
            if i < 0 or x["tc"][i] != t or i not in x["new"]:
                return
            self.alerts.send("panel", A.panel_text(s, x, self.m.panel_record(s), self.m.specs[s], self.settings()["tz"]), practice=bool(self.playback))
        except Exception:                                # a problem here must never stop prices or signals
            traceback.print_exc()

    def on_close(self, s, t):
        """The candle that closed at t. Older closes (after a restart) are recorded but not alerted."""
        f, dec, p, m1 = self.m.compute(s, t)
        if not f["n"] or f["tc"][-1] != t:
            return
        fresh = self.now() - t < 120 + (60 * self.playback.speed if self.playback else 0)
        day = int(f["day"][-1])
        start = int(f["tc"][np.searchsorted(f["day"], day)])
        sig = [x for x in P.signals(f, dec, p, m1, self.m.cost(s), since=start) if x["t"] == t]
        for x in sig:
            x.update(status="open", r=None, exit_t=0, t1_t=0, best=None, fill=None, recorded_late=not fresh)
            have = self.db.signals(self.kind, ids=[x["id"]])
            if have:
                continue
            self.db.add_signals(self.kind, [x], self.m.source)
            self.hub.push(dict(type="signal", id=x["id"], symbol=s, kind=self.kind))
            why = X.summary(f, dec, p, f["n"] - 1, x["dir"])
            note = self._practice_in(x, why)
            if fresh and self.tells(x):
                self.alerts.send("signal", A.signal_text(x, why, self.m.specs[s], self.settings(), p.verdict, self.link(x["id"])) + note, x["id"], practice=bool(self.playback))
        if fresh and not sig and self.settings().get("forming"):
            self._forming(s, f, dec, p)

    def _noise(self):
        if self.kind != "live":
            return
        try:
            PA.noise(self.db, self.m, self.now(), self.settings()["risk_pct"], self.m.specs[NAS])
        except Exception:                                # practice must never stop prices or signals
            traceback.print_exc()

    def _morning(self, now, tz):
        """Once a day from 9 in the morning, owner's time: what the practice accounts did overnight."""
        w = int(to_wall([int(now)], tz)[0])
        day = w // 86400
        if w % 86400 < 9 * 3600 or self.db.get("morning") == day:
            return
        self.db.set("morning", day)
        text = PA.summary_text(self.db, now - 86400)
        if text:
            self.alerts.send("summary", text)

    def _practice_in(self, x, why):
        """The practice account takes the setup, on paper. A problem here must never hold back an alert."""
        if self.kind != "live":
            return ""
        try:
            z = self.settings()
            n = PA.take(self.db, x, self.m.specs[x["symbol"]], z["risk_pct"], why)
            j = self.db.q("SELECT lots,notes FROM journal WHERE n=?", n)[0] if n else None
            return "" if not j else f"\nPractice account: took it, {j['lots']:g} lots." if j["lots"] else f"\nPractice account: {j['notes'][0].lower() + j['notes'][1:]}"
        except Exception:
            traceback.print_exc()
            return ""

    def _practice_out(self, x, upd, m1):
        if self.kind != "live":
            return ""
        try:
            y = {**x, **upd}
            got = PA.finish(self.db, x, self.m.specs[x["symbol"]], upd["status"], upd["r"], upd["fill"], lessons.review(y, m1, X.loss_review))
            return "" if not got else f"\nPractice account: {'+' if got[0] >= 0 else '-'}${abs(got[0]):,.2f}, now ${got[1]:,.2f}."
        except Exception:
            traceback.print_exc()
            return ""

    def tells(self, x):
        """A and A+ go to the phone. Grade B only when the owner switched it on."""
        return x["grade"] in ("A", "A+") or bool(self.settings().get("grade_b"))

    def link(self, i):
        u = self.settings().get("app_url")
        return f"{u.rstrip('/')}/?signal={i}" if u else None

    def _forming(self, s, f, dec, p):
        i = f["n"] - 1
        d, a, n = int(dec["dir"][i]), int(dec["agree"][i]), int(dec["avail"][i])
        key = (s, d, int(f["day"][i]), int(f["session_close"][i]))
        if d and a >= 3 and n - a <= 1 and not dec["shape"][i] and dec["time_ok"][i] and not dec["news"][i] and self.forming.get(s) != key:
            self.forming[s] = key
            self.alerts.send("forming", A.forming_text(s, d, a, n, self.m.specs[s]), practice=bool(self.playback))

    def _follow(self):
        """Re-measure open signals with the same trade code the backtest uses."""
        if time.time() - self.follow_at < (2 if self.playback else 5):
            return
        self.follow_at = time.time()
        now = self.now()
        for x in self.db.signals(self.kind, lo=int(now) - 3 * 86400):
            if x["status"] != "open":
                continue
            s = x["symbol"]
            m1 = store.cut(self.playback.f[s], now) if self.playback else self.m.m1(s, start=x["t"] - 7200)
            o = self._measure(x, m1)
            st = TR.STATUS[int(o["status"][0])]
            upd = dict(id=x["id"], status=st, r=o["r"][0], exit_t=o["exit_t"][0], t1_t=o["t1_t"][0], best=o["mfe"][0], fill=o["fill"][0])
            spec = self.m.specs[s]
            hit1 = int(o["t1_t"][0]) > 0 and not x["t1_t"]
            self.db.set_outcome(self.kind, upd)
            tell = self.tells(x) and not x.get("recorded_late")
            if hit1:
                self.hub.push(dict(type="follow", id=x["id"], what="t1"))
                if tell:
                    self.alerts.send("t1", A.follow_text("t1", x, spec, self.settings()), x["id"], practice=bool(self.playback))
            if st != "open":
                note = self._practice_out(x, upd, m1)
                self.hub.push(dict(type="follow", id=x["id"], what=st))
                if tell:
                    self.alerts.send(st, A.follow_text(st, x, spec, self.settings()) + note, x["id"], practice=bool(self.playback))

    def _measure(self, x, m1):
        dist = x["dist"]
        two = x["plan"] == "two"
        t2 = abs(x["t2"] - x["entry"]) / x["risk"] if two else 2.0
        return TR.outcomes(m1, [x["t"]], [x["close"]], [x["dir"]], [dist], [x["flat"]], self.m.cost(x["symbol"]), x["plan"], t2)


def hours_missed(db, since, until):
    """Market hours since `since` when the engine was not running."""
    mins = np.arange(int(since) // 60, int(until) // 60)
    if not len(mins):
        return dict(open_hours=0, missed_hours=0)
    from engine.timeutil import NY, to_wall
    w = to_wall(mins * 60, NY)
    m, d = (w % 86400) // 60, (w // 86400 + 3) % 7
    op = ~((d == 5) | ((d == 4) & (m >= 1020)) | ((d == 6) & (m < 1080)) | ((m >= 1020) & (m < 1080)))
    up = np.array([r["minute"] for r in db.q("SELECT minute FROM uptime WHERE minute>=? AND minute<?", int(mins[0]), int(mins[-1]) + 1)], np.int64)
    on = np.isin(mins, up)
    return dict(open_hours=round(float(op.sum()) / 60, 1), missed_hours=round(float((op & ~on).sum()) / 60, 1))
