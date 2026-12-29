"""cTrader prices against a pretend cTrader server: view only, demo only, right prices, honest gaps. Also the Linux battery check."""
import json, threading, time, types
import numpy as np, pytest
from websockets.sync.server import serve
from engine.data import ctrader as C, store
from engine.data.mt5 import Mt5Error
from server import live as LV, power

T0 = int(time.time()) // 60 * 60 - 10 * 86400


def bar(t):
    k = t // 60 % 500
    return dict(utcTimestampInMinutes=t // 60, volume="7", low=str(400000000 + k * 1000), deltaOpen=1000, deltaClose="2000", deltaHigh=3000)


class Fake:
    def __init__(self):
        self.scope, self.accounts, self.asked, self.chunk = 0, [dict(ctidTraderAccountId="11", isLive=True, traderLogin=1), dict(ctidTraderAccountId="22", isLive=False, traderLogin=2, brokerTitleShort="Pepperstone")], [], 1000
        self.server = serve(self.talk, "127.0.0.1", 0)
        self.url = f"ws://127.0.0.1:{self.server.socket.getsockname()[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def talk(self, ws):
        self.ws = ws
        for raw in ws:
            m = json.loads(raw); k, p = m["payloadType"], m["payload"]
            self.asked.append((k, p))
            if k == 51:
                continue
            out = {2149: dict(permissionScope=self.scope, ctidTraderAccount=self.accounts), 2112: dict(asset=[dict(assetId="5", name="USD")]), 2121: dict(trader=dict(depositAssetId="5")),
                   2114: dict(symbol=[dict(symbolId="1", symbolName="XAUUSD", enabled=True), dict(symbolId="2", symbolName="NAS100", enabled=True)]),
                   2116: dict(symbol=[dict(symbolId="1", digits=2, lotSize="10000", minVolume="100", stepVolume="100"), dict(symbolId="2", digits=1, lotSize="100", minVolume="10", stepVolume="10")]),
                   2173: dict(accessToken="new", refreshToken="new2", expiresIn="2628000", tokenType="bearer")}.get(k, {})
            if k == 2137:
                a, b = int(p["fromTimestamp"]) // 60000 * 60, int(p["toTimestamp"]) // 1000
                all_ = [t for t in range(a, b + 1, 60) if t % 7200 != 0]                      # some minutes have no ticks
                out = dict(trendbar=[bar(t) for t in all_[-self.chunk:]], hasMore=len(all_) > self.chunk)
            ws.send(json.dumps(dict(clientMsgId=m["clientMsgId"], payloadType=k + 1, payload=out)))
            if k == 2127:
                for x in (dict(symbolId="1", bid="400012000", ask="400032000", timestamp=str(T0 * 1000)), dict(symbolId="1", bid="400022000", timestamp=str(T0 * 1000))):
                    ws.send(json.dumps(dict(payloadType=2131, payload=x)))


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("CTRADER_CLIENT_ID", "a"); monkeypatch.setenv("CTRADER_CLIENT_SECRET", "b"); monkeypatch.delenv("CTRADER_ACCOUNT", raising=False)
    monkeypatch.setattr(C, "TOKEN", tmp_path / "t.json"); monkeypatch.setattr(C, "MATCHED", tmp_path / "m.json")
    C.save_token(dict(accessToken="x", refreshToken="y", expiresIn=2628000))
    f = Fake()
    yield f
    f.server.shutdown()


def soon(f):
    end = time.time() + 5
    while not f() and time.time() < end:
        time.sleep(0.02)
    return f()


def test_prices_sizes_and_time(fake):
    s = C.CtraderSource(fake.url).connect()
    assert s.account == dict(server="Pepperstone demo", demo=True, currency="USD") and s.me == 22
    g, n = s.spec("XAUUSD"), s.spec("NAS100")
    assert (g["contract_size"], g["min_lot"], g["digits"], round(g["tick_value"], 6)) == (100, 0.01, 2, 1.0) and (n["contract_size"], n["min_lot"]) == (1, 0.1)
    assert soon(lambda: (s.tick("XAUUSD") or {}).get("bid") == 4000.22) and s.tick("XAUUSD") == dict(t=T0, bid=4000.22, ask=4000.32) and s.tick("NAS100") is None
    f = s.m1("XAUUSD", T0, T0 + 4 * 86400)
    want = [t for t in range(T0, T0 + 4 * 86400, 60) if t % 7200 != 0]
    assert f["t"].tolist() == want and set(f) == {*store.COLS, "tc"}                            # nothing lost between pages, nothing invented
    k = want[5] // 60 % 500
    assert [f[q][5] for q in "lohc"] == pytest.approx([4000 + k / 100, 4000.01 + k / 100, 4000.03 + k / 100, 4000.02 + k / 100])
    assert f["sp"][0] == pytest.approx(0.15) and np.isnan(f["sp"][1:]).all()                       # spread only where it was seen
    now = int(time.time())
    assert s.m1("XAUUSD", now - 600, now + 600)["tc"][-1] <= time.time()                         # closed candles only


def test_never_a_trading_key_never_a_live_account(fake):
    fake.scope = 1
    with pytest.raises(Mt5Error, match="allowed to trade"):
        C.CtraderSource(fake.url).connect()
    fake.scope, fake.accounts = "SCOPE_VIEW", fake.accounts[:1]
    with pytest.raises(Mt5Error, match="No cTrader demo"):
        C.CtraderSource(fake.url).connect()
    assert C.HOST.startswith("wss://demo.") and not {2106, 2108, 2109, 2110, 2111} & set(C.ASK.values())      # new, cancel, amend, close
    assert "scope=\"accounts\"" in (C.DATA.parent / "tools/ctrader_login.py").read_text(encoding="utf8")


def test_key_is_renewed_and_saved(fake):
    C.save_token(dict(accessToken="x", refreshToken="y", expiresIn=86400))
    C.CtraderSource(fake.url).connect()
    d = json.loads(C.TOKEN.read_text())
    assert (d["access"], d["refresh"]) == ("new", "new2") and [p["accessToken"] for k, p in fake.asked if k == 2102] == ["new"]


def test_dropped_line_is_a_plain_message(fake):
    s = C.CtraderSource(fake.url).connect()
    fake.ws.close()
    assert soon(lambda: s.line.gone)
    for f in (lambda: s.tick("XAUUSD"), lambda: s.m1("XAUUSD", T0, T0 + 600)):
        with pytest.raises(Mt5Error, match="not connected"):
            f()


def test_different_prices_are_never_mixed(fake, monkeypatch, tmp_path):
    s = C.CtraderSource(fake.url).connect()
    real = s.m1("XAUUSD", T0, T0 + 2 * 86400)
    monkeypatch.setattr(store, "path", lambda sym, src: tmp_path / f"{sym}.parquet")
    store.save_m1("XAUUSD", "mt5", {q: v * 1.01 if q in "ohlc" else v for q, v in real.items()})
    with pytest.raises(Mt5Error, match="do not match"):
        C.check(s, "XAUUSD")
    assert not C.MATCHED.exists()
    store.save_m1("XAUUSD", "mt5", real)
    assert C.check(s, "XAUUSD")["ok"] and json.loads(C.MATCHED.read_text())["XAUUSD"]["volume_ratio"] == 1


def test_which_source_is_used(fake, monkeypatch):
    assert LV.price_source().name == "ctrader"
    C.TOKEN.unlink()
    monkeypatch.setattr(LV, "sys", types.SimpleNamespace(platform="win32")); assert LV.price_source().name == "mt5"
    monkeypatch.setattr(LV, "sys", types.SimpleNamespace(platform="linux")); assert LV.price_source().name == "ctrader"


def test_linux_battery(tmp_path):
    def put(d, **f):
        (tmp_path / d).mkdir(exist_ok=True)
        for k, v in f.items():
            (tmp_path / d / k).write_text(v + "\n")
    assert power._linux(tmp_path / "none") is None
    put("BAT0", type="Battery", status="Discharging", capacity="64"); put("AC", type="Mains", online="0"); put("mouse", type="Battery", scope="Device", status="Discharging", capacity="3")
    assert power._linux(tmp_path) == 64
    put("AC", online="1")
    assert power._linux(tmp_path) is None
