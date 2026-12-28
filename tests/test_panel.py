"""The strategy panel: no looking ahead, live equals the test, an honest count, and it never touches signals."""
import types
import numpy as np, pytest
from engine import panel as N, pipeline as P
from engine.config import CONTRACT, GOLD, MARKETS
from engine.data import related, store
from server import alerts as A
from server.live import Live
from server.market import Market


def test_count_needs_two_thirds_and_enough_views():
    row = lambda b, s, none, na=0: [1] * b + [-1] * s + [0] * none + [9] * na
    way = lambda *a: int(N.count(np.array([row(*a)], np.int8))["way"][0])
    assert way(16, 8, 0) == 1 and way(15, 9, 0) == 0 and way(4, 12, 8) == -1
    assert way(11, 0, 13) == 0 and way(11, 0, 11, 2) == 1 and way(0, 0, 24) == 0       # missing data is not "no view"


def test_new_majority_is_told_once(monkeypatch):
    monkeypatch.setattr(N.S, "can_enter", lambda t: np.ones(len(t), bool))
    tc = np.arange(200) * 1800
    way = np.zeros(200, np.int8); way[5:20] = 1; way[25:30] = 1; way[31:35] = -1; way[36:40] = 1; way[150:] = 1
    assert np.flatnonzero(N.starts(tc, way)).tolist() == [5, 31, 36, 150]


@pytest.mark.parametrize("sym", MARKETS)
def test_the_future_cannot_change_a_vote_and_live_equals_the_test(sym):
    m = Market()
    if not store.path(sym, m.source).exists():
        pytest.skip("price history not downloaded")
    last = m.last_time(sym) // 1800 * 1800
    m1 = store.load_m1(sym, m.source, start=last - 500 * 86400)
    f = P.features(sym, N.TF, m1, related.load(sym, m.source, last - 500 * 86400))
    full = store.load_m1(sym, m.source)
    names, v = N.votes(sym, f, store.resample(full, "D1"), store.resample(full, "MN"))
    assert len(names) == 24 and set(np.unique(v)) <= {-1, 0, 1, 9}
    rng = np.random.default_rng(4)
    for i in rng.integers(f["n"] - 6000, f["n"], 3):
        t = int(f["tc"][i])
        x = m.panel(sym, t)
        assert x["tc"][-1] == t
        assert x["votes"].tolist() == v[i].tolist(), [n for n, a, b in zip(names, x["votes"], v[i]) if a != b]


def test_live_alert_is_sent_once_with_its_record():
    sent = []
    tc = np.array([1800, 3600])
    x = dict(names=N.members(GOLD), votes=np.array([1] * 18 + [-1] * 4 + [0] * 2), tc=tc, c=np.array([1.0, 3600.0]), new=np.array([1]),
             q=dict(buy=[0, 18], sell=[0, 4], asked=[24, 24], way=[0, 1]))
    rec = dict(trades=dict(buy=dict(n=604, avg=-0.05, range=[-0.14, 0.04]), sell=dict(n=0)))
    on = dict(panel=True, tz="Asia/Kuala_Lumpur")
    me = types.SimpleNamespace(settings=lambda: on, now=lambda: 3605, playback=None, alerts=types.SimpleNamespace(send=lambda *a, **k: sent.append(a)),
                               m=types.SimpleNamespace(panel=lambda s, t: x, panel_record=lambda s: rec, specs=CONTRACT))
    Live._panel(me, GOLD, 3600)
    assert len(sent) == 1 and sent[0][0] == "panel"
    s = sent[0][1]
    assert "MOST SAY BUY GOLD" in s and "18 buy, 4 sell, 2 no view" in s and "No clear edge" in s and "604 times averaged -0.05R" in s and "not a trade signal" in s
    x["new"] = np.array([0]); Live._panel(me, GOLD, 3600)                 # nothing new
    x["new"] = np.array([1]); on["panel"] = False; Live._panel(me, GOLD, 3600)
    on["panel"] = True; me.now = lambda: 9999; Live._panel(me, GOLD, 3600)  # old news after a restart
    assert len(sent) == 1
