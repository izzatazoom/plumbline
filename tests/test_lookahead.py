"""No looking ahead, no repainting, and live == backtest."""
import numpy as np, pytest
from engine import pipeline as P
from engine.config import GOLD
from engine.data.store import cut
from conftest import COST

KEYS = ("id", "dir", "grade", "votes", "entry", "stop", "t1", "t2", "regime", "session", "expires")
TFS = ["M5", "M15", "M30", "H1"]


def key(s):
    return {k: (round(s[k], 6) if isinstance(s[k], float) else s[k]) for k in KEYS}


def preset(sym, tf):
    return P.Preset(sym, tf, counted=list(P.GROUPS))


def cut_related(r, end):
    out = {}
    for k, d in r.items():
        n = int(np.searchsorted(d["tc"], end, side="right"))
        out[k] = {q: a[:n] for q, a in d.items()}
    return out


@pytest.mark.parametrize("tf", TFS)
def test_cutting_the_future_changes_nothing(real, ev, tf):
    sym, m1, rel = real
    f, d, full = P.run(sym, m1, rel, ev, preset(sym, tf), COST[sym])
    assert len(full) > 20
    rng = np.random.default_rng(3)
    lo, hi = m1["t"][int(len(m1["t"]) * .5)], m1["t"][-1]
    for end in rng.integers(lo, hi, 4):
        end = int(end)
        g, e, part = P.run(sym, cut(m1, end), cut_related(rel, end), ev, preset(sym, tf), COST[sym])
        n = g["n"]
        for name, v in g["votes"].items():
            assert np.array_equal(v, f["votes"][name][:n]), name
        for name in ("big", "regime"):
            assert np.array_equal(g[name], f[name][:n]), name
        for name, v in g["levels"].items():
            assert np.array_equal(v, f["levels"][name][:n], equal_nan=True), name
        assert np.array_equal(e["fire"], d["fire"][:n])
        past = [key(s) for s in full if s["t"] <= g["tc"][-1]]
        assert [key(s) for s in part] == past


@pytest.mark.parametrize("tf", TFS)
def test_live_slice_equals_backtest(real, ev, tf):
    """Live loads only recent history. It must give the same signals as the full backtest."""
    sym, m1, rel = real
    _, _, full = P.run(sym, m1, rel, ev, preset(sym, tf), COST[sym])
    end = m1["t"][-1]
    start = int(end - 480 * 86400)
    k = int(np.searchsorted(m1["t"], start))
    slice_ = {q: a[k:] for q, a in m1.items()}
    since = int(end - 60 * 86400)
    _, _, live = P.run(sym, slice_, rel, ev, preset(sym, tf), COST[sym], since=since)
    assert [key(s) for s in live] == [key(s) for s in full if s["t"] >= since]
    assert len(live) > 0


def test_forming_candle_is_ignored(real, ev):
    sym, m1, rel = real
    end = int(m1["t"][-1] // 3600 * 3600 - 600)      # ten minutes before the hour
    f = P.features(sym, "H1", cut(m1, end), rel)
    assert f["tc"][-1] <= end


def test_votes_use_real_unavailable(real, ev):
    sym, m1, rel = real
    f = P.features(sym, "M15", m1, {k: v for k, v in rel.items() if k == "none"})
    g = P.group_votes(f, preset(sym, "M15"))
    assert (g[:, 5] == 9).all()


def test_lab_shortcut_matches_the_real_engine(real, ev):
    """The fast scoring used in tuning must pick the same trades with the same results as pipeline.signals."""
    from engine.backtest.run import Lab
    sym, m1, rel = real
    lab = Lab.__new__(Lab)
    p = preset(sym, "M15")
    f, d, sig = P.run(sym, m1, rel, ev, p, COST[sym])
    from engine import news, sessions as S
    lab.__dict__.update(symbol=sym, tf="M15", m1=m1, f=f, ev=ev, cost=COST[sym], tc=f["tc"], big=f["big"], cache={}, flat=S.flat_time(f["t"]),
                        time_ok=S.can_enter(f["tc"]) & ~news.paused(f["tc"], ev, 30), sess=f["session_close"])
    i, r = lab.trades(p, 0, 2**62)
    want = [(s["bar"], round(s["r"], 9)) for s in sig if s["status"] != "expired"]
    assert [(int(a), round(float(b), 9)) for a, b in zip(i, r)] == want
