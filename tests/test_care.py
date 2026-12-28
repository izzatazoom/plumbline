"""Looking after the system itself: fresh outside data, no lost alerts, warnings about the laptop, daily copies."""
import json, sqlite3, types
import numpy as np, pytest
from engine.data import related
from engine.data.mt5 import Mt5Error, Mt5Source
from server import alerts as A, live as LV
from server.db import DB


@pytest.fixture
def db(tmp_path):
    return DB(tmp_path / "x.db")


def answer(n):
    return json.dumps(dict(chart=dict(result=[dict(timestamp=list(range(n)), indicators=dict(quote=[dict(close=[1.0] * n)]))])))


def test_partial_download_never_replaces_good_history(tmp_path, monkeypatch):
    monkeypatch.setattr(related, "RAW", tmp_path)
    say = lambda n: monkeypatch.setattr(related.httpx, "get", lambda *a, **k: types.SimpleNamespace(text=answer(n), json=lambda: json.loads(answer(n)), raise_for_status=lambda: None))
    size = lambda: len(json.loads((tmp_path / "yahoo_TNX.json").read_text())["chart"]["result"][0]["timestamp"])
    say(100); assert related.refresh_daily() == [] and size() == 100
    say(20); assert set(related.refresh_daily()) == set(related.DAILY) and size() == 100
    say(101); assert related.refresh_daily() == [] and size() == 101


def test_mt5_restarting_is_a_plain_message():
    s = Mt5Source(); s.symbols = dict(XAUUSD="XAUUSD"); s.mt5 = types.SimpleNamespace(symbol_info=lambda n: None)
    with pytest.raises(Mt5Error, match="starting"):
        s.m1("XAUUSD", 0, 60)


def test_alert_is_sent_again_after_an_internet_drop(db, monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x"); monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(A, "PRACTICE", tmp_path / "p.txt"); monkeypatch.setattr(A, "RETRY", (0, 0, 0))
    monkeypatch.setattr(A.threading, "Thread", lambda target, args, daemon: types.SimpleNamespace(start=lambda: target(*args)))
    tries = []
    def post(*a, **k):
        tries.append(1)
        if len(tries) < 3:
            raise A.httpx.ConnectError("down")
        return types.SimpleNamespace(status_code=200)
    monkeypatch.setattr(A.httpx, "post", post)
    A.Alerts(db).send("signal", "BUY")
    assert len(tries) == 3 and db.q("SELECT ok FROM alerts")[0]["ok"] == 1


def caring(db, monkeypatch, last, now, left):
    monkeypatch.setattr(LV, "market_open", lambda t=None: True); monkeypatch.setattr(LV.power, "battery", lambda: left[0])
    if last:
        db.x("INSERT INTO uptime VALUES(?)", last // 60)
    m = types.SimpleNamespace(source="mt5")
    sent = []
    e = LV.Live(m, db, types.SimpleNamespace(send=lambda k, t, *a, **q: sent.append(t), mode="practice"), None, lambda: dict(tz="Asia/Kuala_Lumpur"))
    e.daily_at = 2**60
    return e, sent


def test_battery_is_told_once_each_time_it_is_unplugged(db, monkeypatch):
    left, now = [40], 1_798_441_200
    e, sent = caring(db, monkeypatch, None, now, left)
    for i, x in enumerate([40, 39, None, 80, 79]):
        left[0] = x; e._care(None, now + 30 * i)
    assert len(sent) == 2 and "ON BATTERY (40%)" in sent[0] and "80%" in sent[1]


def test_coming_back_after_sleep_says_what_was_missed(db, monkeypatch):
    now = 1_798_441_200                                     # a Monday afternoon, market open
    e, sent = caring(db, monkeypatch, now - 2 * 3600, now, [None])
    e._care(None, now); e._care(None, now + 30)
    assert len(sent) == 1 and sent[0].startswith("BACK ON") and "missed 2 market hours" in sent[0]


def test_daily_copy_opens_and_old_ones_are_trimmed(db, tmp_path):
    db.set("a", 1)
    d = tmp_path / "b"; d.mkdir()
    for i in range(10, 30): (d / f"plumbline-202601{i}.db").write_text("old")
    (d / "keep-me.txt").write_text("mine")
    p = db.backup(d)
    c = sqlite3.connect(p); assert c.execute("SELECT v FROM kv WHERE k='a'").fetchone()[0] == "1"; c.close()
    assert len(list(d.glob("plumbline-*.db"))) == 14 and p.exists() and (d / "keep-me.txt").exists()


def test_result_on_other_markets_is_told_straight():
    from engine.backtest.elsewhere import message
    x = lambda s, a: dict(groups=dict(NAS100=dict(markets=[dict(market="US500")], together=dict(avg=a, n=486), support=s)))
    assert "-0.07R" in message(x(False, -0.07)) and "may be luck" in message(x(False, -0.07)) and "not proof" in message(x(True, 0.1))
