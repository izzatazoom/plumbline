"""SQLite storage. Signals are write-once: the database itself refuses to change or delete them."""
import json, sqlite3, threading, time
from engine.config import DATA

PATH = DATA / "plumbline.db"
_l = threading.RLock()

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS signals(
  id TEXT, kind TEXT, symbol TEXT, tf TEXT, t INTEGER, dir INTEGER, grade TEXT, unseen INTEGER DEFAULT 1,
  version TEXT, source TEXT, created REAL, body TEXT, PRIMARY KEY(kind,id));
CREATE INDEX IF NOT EXISTS sig_t ON signals(kind,symbol,t);
CREATE TRIGGER IF NOT EXISTS sig_no_update BEFORE UPDATE ON signals BEGIN SELECT RAISE(ABORT,'signals never change'); END;
CREATE TRIGGER IF NOT EXISTS sig_no_delete BEFORE DELETE ON signals WHEN OLD.kind IN ('live','demo','real')
  BEGIN SELECT RAISE(ABORT,'signals are never deleted'); END;
CREATE TABLE IF NOT EXISTS outcomes(
  id TEXT, kind TEXT, status TEXT, r REAL, exit_t INTEGER, t1_t INTEGER, best REAL, fill REAL, final INTEGER, updated REAL, PRIMARY KEY(kind,id));
CREATE TRIGGER IF NOT EXISTS out_final BEFORE UPDATE ON outcomes WHEN OLD.final=1 BEGIN SELECT RAISE(ABORT,'result is final'); END;
CREATE TABLE IF NOT EXISTS journal(n INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, t INTEGER, symbol TEXT, dir INTEGER, signal_id TEXT,
  account TEXT, lots REAL, entry REAL, exit REAL, pnl REAL, r REAL, mood TEXT, notes TEXT);
CREATE TRIGGER IF NOT EXISTS journal_auto_keep BEFORE DELETE ON journal WHEN OLD.account='auto' BEGIN SELECT RAISE(ABORT,'practice trades are never deleted'); END;
CREATE TRIGGER IF NOT EXISTS journal_noise_keep BEFORE DELETE ON journal WHEN OLD.account='noise' BEGIN SELECT RAISE(ABORT,'practice trades are never deleted'); END;
CREATE TABLE IF NOT EXISTS replays(n INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, symbol TEXT, tf TEXT, t INTEGER, signal_id TEXT, answer INTEGER,
  correct INTEGER, points INTEGER, r REAL, info TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS alerts(n INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, kind TEXT, signal_id TEXT, text TEXT, channel TEXT, ok INTEGER);
CREATE TABLE IF NOT EXISTS uptime(minute INTEGER PRIMARY KEY);
"""


def connect(path=None):
    c = sqlite3.connect(path or PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


class DB:
    def __init__(self, path=None):
        self.c = connect(path)

    def q(self, sql, *a):
        with _l:
            return [dict(r) for r in self.c.execute(sql, a).fetchall()]

    def x(self, sql, *a):
        with _l:
            r = self.c.execute(sql, a)
            self.c.commit()
            return r.lastrowid

    def get(self, k, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", k)
        return json.loads(r[0]["v"]) if r else default

    def set(self, k, v):
        self.x("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, json.dumps(v))

    def backup(self, folder=None, keep=14):
        """A safe daily copy of the whole record. Only this function's own old copies are removed."""
        d = folder or DATA / "backups"
        d.mkdir(exist_ok=True)
        p = d / f"plumbline-{time.strftime('%Y%m%d')}.db"
        tmp = p.with_suffix(".tmp")
        with _l:
            to = sqlite3.connect(tmp)
            self.c.backup(to)
            to.close()
        tmp.replace(p)
        for old in sorted(d.glob("plumbline-????????.db"))[:-keep]:
            old.unlink()
        return p

    # ---- signals
    def add_signals(self, kind, sigs, source, unseen_from=0):
        now = time.time()
        with _l:
            for s in sigs:
                body = {k: v for k, v in s.items() if k not in ("status", "r", "exit_t", "t1_t", "best", "fill")}
                self.c.execute("INSERT OR IGNORE INTO signals VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                               (s["id"], kind, s["symbol"], s["tf"], s["t"], s["dir"], s["grade"], int(s["t"] >= unseen_from), s["version"], source, now, json.dumps(body)))
                self.set_outcome(kind, s, commit=False)
            self.c.commit()

    def set_outcome(self, kind, s, commit=True):
        final = int(s["status"] != "open")
        with _l:
            self.c.execute("""INSERT INTO outcomes VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET status=excluded.status,
                r=excluded.r,exit_t=excluded.exit_t,t1_t=excluded.t1_t,best=excluded.best,fill=excluded.fill,final=excluded.final,updated=excluded.updated
                WHERE outcomes.final=0""", (s["id"], kind, s["status"], _n(s["r"]), int(s["exit_t"]), int(s["t1_t"]), _n(s["best"]), _n(s["fill"]), final, time.time()))
            if commit:
                self.c.commit()

    def replace_backtest(self, sigs, source, unseen_from):
        """Backtest rows are a recalculation, not history that was shown live, so they may be rebuilt as a whole."""
        with _l:
            self.c.execute("DELETE FROM outcomes WHERE kind='backtest' AND id LIKE ?", (sigs[0]["symbol"] + "-%",)) if sigs else None
            self.c.execute("DELETE FROM signals WHERE kind='backtest' AND symbol=?", (sigs[0]["symbol"],)) if sigs else None
            self.c.commit()
        self.add_signals("backtest", sigs, source, unseen_from)

    def signals(self, kind=None, symbol=None, lo=0, hi=2**60, unseen=None, limit=100000, ids=None):
        w, a = ["s.t>=?", "s.t<=?"], [lo, hi]
        if kind:
            ks = kind if isinstance(kind, (list, tuple)) else [kind]
            w.append(f"s.kind IN ({','.join('?' * len(ks))})")
            a += list(ks)
        if symbol:
            w.append("s.symbol=?"); a.append(symbol)
        if unseen is not None:
            w.append("s.unseen=?"); a.append(int(unseen))
        if ids is not None:
            w.append(f"s.id IN ({','.join('?' * len(ids))})"); a += list(ids)
        rows = self.q(f"""SELECT s.kind,s.unseen,s.source,s.body,o.status,o.r,o.exit_t,o.t1_t,o.best,o.fill FROM signals s
            LEFT JOIN outcomes o ON o.id=s.id AND o.kind=s.kind WHERE {' AND '.join(w)} ORDER BY s.t DESC LIMIT {int(limit)}""", *a)
        out = []
        for r in rows:
            b = json.loads(r.pop("body"))
            b.update(r)
            b["result"] = result_word(b)
            out.append(b)
        return out


def _n(x):
    return None if x is None or x != x else float(x)


def result_word(s):
    if s["status"] in ("open", "expired"):
        return s["status"]
    r = s["r"] or 0
    return "win" if r > 0.05 else "loss" if r < -0.05 else "breakeven"
