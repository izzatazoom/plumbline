"""Replay practice. The browser only ever receives candles up to the current replay moment."""
import random, time, uuid
import numpy as np
from engine import explain as X, pipeline as P, sessions as S, trade as TR
from engine.config import MARKETS, TF_MIN

HIDE = 7 * 86400


class Replay:
    def __init__(self, market, db):
        self.m, self.db, self.s = market, db, {}

    def start(self, symbol=None, day=None):
        """day: 'YYYY-MM-DD' (New York), or None for a random day with the date hidden."""
        sym = symbol or random.choice(MARKETS)
        p = self.m.presets[sym]
        sigs = [x for x in self.db.signals("backtest", sym) if x["status"] != "open"]
        hidden = day is None
        if hidden:
            pick = random.choice(sigs) if sigs and random.random() < 0.8 else None
            t = pick["t"] if pick else random.randint(int(np.datetime64("2016-01-04", "s").astype(int)), self.m.last_time(sym) - 40 * 86400)
        else:
            t = int(np.datetime64(day, "s").astype(np.int64)) + 15 * 3600
        f, dec, p, _ = self.m.at(sym, t)
        # the whole New York trading day that contains t
        i = int(np.searchsorted(f["tc"], t, side="right")) - 1
        d = f["day"][min(i, f["n"] - 1)]
        idx = np.flatnonzero(f["day"] == d)
        if len(idx) < 10:
            raise ValueError("The market was closed that day. Pick another date.")
        end_t = int(f["tc"][idx[-1]])
        # recompute with the day fully inside the slice, then keep only this day's signals
        f, dec, p, m1 = self.m.compute(sym, self.m.block_end(sym, end_t))
        end = int(np.searchsorted(f["tc"], end_t))
        day_i = np.flatnonzero(f["day"] == d)
        ses = f["session_close"][day_i]
        k0 = int(day_i[np.argmax(ses >= 0)])
        day_sigs = {x["t"]: x for x in P.signals(f, dec, p, m1, self.m.cost(sym), since=int(f["tc"][day_i[0]])) if x["t"] <= end_t}
        cand = [int(f["tc"][q]) for q in day_i if f["session_close"][q] >= 0 and dec["time_ok"][q] and int(f["tc"][q]) not in day_sigs]
        near = [c for c in cand if all(abs(c - s) > 6 * TF_MIN[p.tf] * 60 for s in day_sigs)]
        decoys = set(random.sample(near, min(len(near), 1 if day_sigs else 2)))
        if day_sigs and hidden:                    # start a little before something happens
            k0 = max(k0, int(np.searchsorted(f["tc"], min(day_sigs))) - random.randint(6, 14))
        rid = uuid.uuid4().hex[:12]
        shift = (int(f["t"][k0]) - int(np.datetime64("2001-01-01", "s").astype(int))) // HIDE * HIDE if hidden else 0
        self.s[rid] = dict(symbol=sym, tf=p.tf, f=f, dec=dec, p=p, m1=m1, i=k0, end=end, sigs=day_sigs, decoys=decoys, hidden=hidden, shift=shift,
                           ask=None, open=None, at=time.time(), day=int(d), score=0, asked=0)
        while len(self.s) > 6:
            self.s.pop(next(iter(self.s)))
        r = self.s[rid]
        a = max(0, k0 - 400)
        return dict(id=rid, symbol=sym, tf=p.tf, hidden=hidden, candles=self._bars(r, a, k0 + 1), sessions=self._sessions(r, a, k0 + 1), levels=self._levels(r), left=end - k0,
                    date=None if hidden else str(np.datetime64(int(d), "D")))

    def _bars(self, r, a, b):
        f = r["f"]
        return [[int(f["t"][q]) - r["shift"], *(round(float(f[k][q]), 2) for k in "ohlc"), None if f["v"][q] != f["v"][q] else int(f["v"][q])] for q in range(a, b)]

    def _sessions(self, r, a, b):
        return [int(x) for x in S.label(r["f"]["t"][a:b])]

    def _levels(self, r):
        return [dict(price=x["price"], name=x["name"], key=x["key"]) for x in X.levels(r["f"], r["i"])[:5]]

    def step(self, rid):
        r = self.s[rid]
        if r["ask"]:
            return dict(waiting=True)
        if r["i"] >= r["end"]:
            return dict(done=True, score=r["score"], asked=r["asked"], date=str(np.datetime64(r["day"], "D")))
        r["i"] += 1
        i, f = r["i"], r["f"]
        out = dict(bar=self._bars(r, i, i + 1)[0], session=int(S.label(f["t"][i:i + 1])[0]), left=r["end"] - i)
        if i == 0 or f["session_close"][i] != f["session_close"][i - 1]:
            out["levels"] = self._levels(r)
        now = int(f["tc"][i])
        o = r["open"]
        if o and now >= o["exit_t"] > 0:
            out["result"] = self._result(r)
            r["open"] = None
        if (now in r["sigs"] and not r["open"]) or now in r["decoys"]:
            r["ask"] = now
            out["ask"] = True
        return out

    def answer(self, rid, choice):
        """choice: 1 buy, -1 sell, 0 skip. Reveals the system's view of this moment, never what happens next."""
        r = self.s[rid]
        t, f = r["ask"], r["f"]
        if t is None:
            return dict(error="Nothing to answer right now.")
        r["ask"] = None
        sig = r["sigs"].get(t)
        i = int(np.searchsorted(f["tc"], t))
        right = sig["dir"] if sig else 0
        good = int(choice == right)
        r["asked"] += 1
        r["score"] += good
        ex = X.build(f, r["dec"], r["p"], i, sig or dict(dir=int(f["big"][i]) or 1, stop=float(f["low10"][i]), t=t))
        sh = r["shift"]
        for x in ex["drawings"]:
            for k in ("t", "t1", "t2"):
                if k in x:
                    x[k] -= sh
            if "points" in x:
                x["points"] = [[a - sh, b] for a, b in x["points"]]
        n = self.db.x("INSERT INTO replays(created,symbol,tf,t,signal_id,answer,correct,points,r,info) VALUES(?,?,?,?,?,?,?,?,?,?)", time.time(), r["symbol"], r["tf"], t,
                      sig["id"] if sig else None, choice, good, good, None, __import__("json").dumps(dict(regime=ex["regime"], session=ex["session"], grade=sig["grade"] if sig else None, dir=right)))
        out = dict(correct=bool(good), right=right, explain=ex, score=r["score"], asked=r["asked"])
        if sig:
            r["open"] = dict(sig, row=n, choice=choice)
            pub = {k: sig[k] for k in ("symbol", "tf", "dir", "grade", "entry", "stop", "t1", "t2", "limit", "plan", "agree", "avail")}
            out["signal"] = dict(pub, t=t - sh, expires=sig["expires"] - sh)
        else:
            out["text"] = "There was no setup here. Skipping was the right call."
            if ex["groups"]:
                agree = ex["agree"]
                out["text"] = f"No setup here: only {agree} of {ex['counted']} counted groups agreed with the big direction, or price was too close to a key level." 
        return out

    def _result(self, r):
        o = r["open"]
        self.db.x("UPDATE replays SET r=? WHERE n=?", o["r"], o["row"])
        took = o["choice"] == o["dir"]
        word = "won" if o["r"] > 0.05 else "lost" if o["r"] < -0.05 else "broke even"
        return dict(r=round(o["r"], 2), status=o["status"], took=took, exit_t=o["exit_t"] - r["shift"],
                    text=f"That setup {word}: {o['r']:+.2f}R after costs." + ("" if took else " You did not take it."))

    def progress(self):
        import json
        rows = self.db.q("SELECT * FROM replays ORDER BY n")
        out = dict(total=len(rows), correct=sum(x["correct"] for x in rows), weeks=[], weak=[])
        if not rows:
            return out
        b = [x["correct"] for x in rows]
        k = 10
        out["trend"] = [round(100 * sum(b[max(0, i - k + 1):i + 1]) / len(b[max(0, i - k + 1):i + 1])) for i in range(len(b))]
        g = {}
        for x in rows:
            z = json.loads(x["info"])
            kind = "No setup (should skip)" if not z["dir"] else f"{'Buy' if z['dir'] > 0 else 'Sell'} setups"
            for name in (kind, f"{z['session']} session", f"{z['regime']} market"):
                a = g.setdefault(name, [0, 0])
                a[0] += 1
                a[1] += x["correct"]
        out["weak"] = sorted([dict(name=n, n=a[0], right=round(100 * a[1] / a[0])) for n, a in g.items()], key=lambda x: x["right"])
        return out
