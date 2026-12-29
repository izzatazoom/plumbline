"""The app's promises: signals are write-once, replay hides the future, strangers are kept out, live equals backtest."""
import json, os, sqlite3, time
import numpy as np, pytest
from fastapi.testclient import TestClient
from engine import news, pipeline as P, trade as TR
from engine.config import CONTRACT, GOLD, MARKETS
from engine.data import related, store
from server import alerts as A, demo
from server.app import create
from server.db import DB
from server.live import market_open
from server.market import WARM, Market

pytestmark = pytest.mark.skipif(not all(store.path(s, "histdata").exists() for s in MARKETS), reason="price history not downloaded")
utc = lambda s: int(np.datetime64(s, "s").astype(np.int64))


def fake_signal(i=1, kind="live", t=1_790_000_000, dir=1, r=-1.0, status="loss", grade="A"):
    return dict(id=f"XAUUSD-M30-{t + i * 1800}", symbol=GOLD, tf="M30", t=t + i * 1800, dir=dir, grade=grade, agree=4, avail=5, votes=[1, 1, 1, 1, 0, 9], regime=1, session=1, bar=0,
                entry=4000.0, stop=3990.0 if dir > 0 else 4010.0, t1=4010.0 if dir > 0 else 3990.0, t2=4030.0 if dir > 0 else 3970.0, risk=10.0, plan="two", dist=9.6, atr=6.0, close=3999.6,
                expires=t + i * 1800 + 3600, flat=t + i * 1800 + 30000, limit=4003.0, version="v1", status=status, r=r, fill=4000.0, t1_t=0, exit_t=t + i * 1800 + 900 if status != "open" else 0, best=0.4)


@pytest.fixture()
def db(tmp_path):
    return DB(tmp_path / "t.db")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "PRACTICE", tmp_path / "alerts.txt")
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "APP_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    app = create(live=False, db=DB(tmp_path / "c.db"))
    return TestClient(app), app


# ---------------------------------------------------------------- write-once
def test_live_signals_can_never_change_or_disappear(db):
    s = fake_signal()
    db.add_signals("live", [s], "mt5")
    with pytest.raises(sqlite3.DatabaseError):
        db.x("DELETE FROM signals WHERE kind='live'")
    with pytest.raises(sqlite3.DatabaseError):
        db.x("UPDATE signals SET grade='B'")
    db.add_signals("live", [{**s, "entry": 1.0, "grade": "B"}], "mt5")           # sending it again changes nothing
    x = db.signals("live")
    assert len(x) == 1 and x[0]["entry"] == 4000.0 and x[0]["grade"] == "A"


def test_a_finished_loss_stays_a_loss(db):
    s = fake_signal()
    db.add_signals("live", [s], "mt5")
    db.set_outcome("live", {**s, "status": "win", "r": 3.0})
    assert db.signals("live")[0]["result"] == "loss"
    db.replace_backtest([fake_signal(2, "backtest")], "histdata", 0)
    assert len(db.signals("live")) == 1


# ---------------------------------------------------------------- access
def test_other_devices_need_the_password(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-only-word")
    app = create(live=False, db=DB(tmp_path / "p.db"))
    c = TestClient(app, client=("192.168.1.50", 1000))
    assert c.get("/api/settings").status_code in (401, 404, 405) and c.get("/api/journal").status_code == 401
    assert c.post("/api/login", json=dict(password="wrong")).status_code == 403
    assert c.post("/api/login", json=dict(password="test-only-word")).status_code == 200
    assert c.get("/api/journal").status_code == 200
    d = TestClient(app, client=("192.168.1.51", 1000))
    codes = [d.post("/api/login", json=dict(password="no")).status_code for _ in range(7)]
    assert codes[-1] == 429


def test_without_a_password_only_this_computer_gets_in(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "")
    app = create(live=False, db=DB(tmp_path / "p.db"))
    assert TestClient(app, client=("192.168.1.50", 1)).get("/api/journal").status_code == 401
    assert TestClient(app, client=("127.0.0.1", 1)).get("/api/journal").status_code == 200
    assert TestClient(app, client=("127.0.0.1", 1), headers={"x-forwarded-for": "8.8.8.8"}).get("/api/journal").status_code == 401


def test_the_plain_phone_address_moves_to_the_secure_one(tmp_path):
    c = TestClient(create(live=False, db=DB(tmp_path / "p.db")), client=("127.0.0.1", 1), follow_redirects=False)
    get = lambda host, proto, path="/": c.get(path, headers={"host": host, "x-forwarded-for": "100.1.1.1", **({"x-forwarded-proto": proto} if proto == "https" else {})})      # Tailscale labels only the secure one
    r = get("box.example.ts.net", "http")
    assert r.status_code == 307 and r.headers["location"] == "https://box.example.ts.net/"
    assert get("box.example.ts.net", "https").status_code != 307 and get("evil.example.com", "http").status_code != 307
    assert get("box.example.ts.net", "http", "/api/journal").status_code == 401 and c.get("/").status_code != 307


# ---------------------------------------------------------------- replay
def test_replay_never_sends_the_future(client):
    c, app = client
    r = c.post("/api/replay", json=dict(symbol=GOLD, day="2025-03-12")).json()
    last = r["candles"][-1][0]
    assert not r["hidden"] and all(a[0] <= last for a in r["candles"])
    rp = 0
    for _ in range(400):
        x = c.post(f"/api/replay/{r['id']}/step", json={}).json()
        if x.get("done"):
            break
        assert len([k for k in x if k == "bar"]) == 1 and x["bar"][0] > last
        last = x["bar"][0]
        if x.get("ask"):
            assert "signal" not in x and "explain" not in x                        # the answer is hidden until you choose
            again = c.post(f"/api/replay/{r['id']}/step", json={}).json()
            assert again == dict(waiting=True)
            a = c.post(f"/api/replay/{r['id']}/answer", json=dict(choice=0)).json()
            assert "r" not in (a.get("signal") or {}) and "status" not in (a.get("signal") or {})   # nor is the outcome leaked
            pts = [p[0] for d in a["explain"]["drawings"] for p in d.get("points", [])]
            assert not pts or max(pts) <= last
            rp += 1
    assert x.get("done") and rp >= 1


def test_hidden_date_stays_hidden(client):
    c, _ = client
    r = c.post("/api/replay", json=dict(symbol=GOLD)).json()
    assert r["hidden"] and r["date"] is None and r["candles"][-1][0] < utc("2002-01-01")


def test_bad_verdict_stays_visible_on_new_prices(tmp_path, monkeypatch):
    """Switching to live prices must not hide the last backtest, and must not borrow a pass from other prices."""
    from server import market
    monkeypatch.setattr(market, "REPORTS", tmp_path)
    m = Market.__new__(Market)
    m.source = "mt5"
    put = lambda src, v: (tmp_path / f"result_{GOLD}_{src}.json").write_text(json.dumps(dict(source=src, verdict=v)))
    assert m.result(GOLD) is None
    put("histdata", "Failed")
    assert m.result(GOLD)["verdict"] == "Failed" and m.result_label() == "Not Pepperstone prices"
    put("histdata", "Passed")
    assert m.result(GOLD)["verdict"] == "Unproven"
    put("mt5", "Weak")
    assert m.result(GOLD)["verdict"] == "Weak" and m.result_label() == "Pepperstone prices"


# ---------------------------------------------------------------- alerts
def test_alert_reads_like_the_mt5_order_screen():
    s = fake_signal(status="open")
    z = dict(balance=100.0, risk_pct=1.0, tz="Asia/Kuala_Lumpur")
    L = A.signal_text(s, "Trend up", CONTRACT[GOLD], z).split("\n")
    assert [x.split(":")[0] for x in L[1:6]] == ["Lot size", "Entry", "Stop loss", "Take profit", "Risk"]
    assert L[0].startswith("BUY GOLD") and any("DEMO ONLY" in x for x in L) and any("Unproven" in x for x in L)
    big = A.signal_text(s, "Trend up", CONTRACT[GOLD], {**z, "balance": 5000.0}).split("\n")
    assert any("close half" in x for x in big) and not any("DEMO ONLY" in x for x in big)
    assert "protected, not risk free" in A.follow_text("t1", s, CONTRACT[GOLD], {**z, "balance": 5000.0})
    assert "certain" not in "\n".join(L).lower() and "guarantee" not in "\n".join(L).lower()


def test_practice_alert_goes_to_a_file(client, tmp_path):
    c, _ = client
    assert c.get("/api/alerts").json()["mode"] == "practice"
    assert c.post("/api/alerts/test", json={}).json()["ok"]
    assert "Test message" in (tmp_path / "alerts.txt").read_text(encoding="utf8")


# ---------------------------------------------------------------- settings and sizing
def test_risk_can_never_go_above_one_percent(client):
    c, _ = client
    assert c.post("/api/settings", json=dict(risk_pct=5)).json()["risk_pct"] == 1.0


# ---------------------------------------------------------------- live equals backtest, through the server's own code path
@pytest.mark.parametrize("sym", MARKETS)
def test_server_live_path_equals_backtest(sym):
    m = Market()
    p = m.presets[sym]
    a, b = utc("2026-09-14T00:00"), utc("2026-09-19T00:00")
    m1 = store.load_m1(sym, m.source, start=a - WARM, end=b)
    f, d, full = P.run(sym, m1, related.load(sym, m.source, a - WARM, b), m.ev, p, m.cost(sym), since=a)
    want = {x["t"]: (x["dir"], x["grade"], round(x["entry"], 6), round(x["stop"], 6), round(x["t2"], 6)) for x in full}
    got = {}
    closes = [int(t) for t in f["tc"] if t >= a]
    check = [t for t in closes if t in want] + closes[::23]                        # every signal, and a spread of candles without one
    for t in sorted(set(check)):
        g, dec, q, mm = m.compute(sym, t)
        assert g["tc"][-1] == t
        day = int(g["day"][-1])
        for x in P.signals(g, dec, q, mm, m.cost(sym), since=int(g["tc"][np.searchsorted(g["day"], day)])):
            if x["t"] == t:
                got[t] = (x["dir"], x["grade"], round(x["entry"], 6), round(x["stop"], 6), round(x["t2"], 6))
    assert got == want


# ---------------------------------------------------------------- demo test maths
def test_demo_verdict_follows_the_rules(db):
    class M:
        presets = {s: type("p", (), dict(version=lambda self: "v1"))() for s in MARKETS}
        specs = {s: dict(CONTRACT[s]) for s in MARKETS}
        rng = np.random.default_rng(0)
        trades = [dict(r=float(x), status="closed") for x in rng.normal(0.15, 1.0, 600)]
        def result(self, s):
            return dict(trades=self.trades, need_trades=50, weekly=5, verdict="Passed")
    m, now = M(), 1_790_000_000 + 40 * 86400
    st = dict(started=1_790_000_000, versions={s: "v1" for s in MARKETS}, need={s: dict(trades=50) for s in MARKETS})
    db.set("demo", st)
    z = dict(balance=100.0, risk_pct=1.0)
    assert demo.report(db, m, z, now=now, write=False)["verdict"] == "keep testing"
    rng = np.random.default_rng(3)
    db.add_signals("live", [fake_signal(i, r=float(x), status="closed") for i, x in enumerate(rng.normal(0.15, 1.0, 60))], "mt5")
    assert demo.report(db, m, z, now=now, write=False)["verdict"] == "ready"
    db2 = DB(":memory:")
    db2.set("demo", st)
    db2.add_signals("live", [fake_signal(i, r=-1.0) for i in range(60)], "mt5")
    assert demo.report(db2, m, z, now=now, write=False)["verdict"] == "stop"
    assert demo.health(db2, m)[GOLD]["broken"]                                    # monitoring sends the market back to Unproven


def test_market_hours():
    assert not market_open(utc("2026-10-03T12:00"))            # Saturday
    assert market_open(utc("2026-10-06T12:00")) and not market_open(utc("2026-10-06T21:30"))
