"""The practice account: takes every live setup by itself, on paper, and its record cannot be tidied up."""
import sqlite3, types
import numpy as np, pytest
from engine import noise as NO
from engine.data import store
from engine.timeutil import NY, to_wall
from engine.config import CONTRACT, GOLD, NAS
from server import journal as J, live as LV, practice as PA
from server.db import DB

SPEC = dict(CONTRACT[GOLD], commission_per_lot=0.0)


def sig(i="a", **k):
    return {**dict(id=i, symbol=GOLD, tf="H1", t=1_800_000_000, dir=1, grade="B", version="v", plan="two", entry=4000.0, stop=3990.0, risk=10.0, status="open", r=None, exit_t=0, t1_t=0, best=None, fill=None), **k}


@pytest.fixture
def db(tmp_path):
    d = DB(tmp_path / "x.db"); PA.begin(d, 5200)
    return d


def test_takes_one_percent_and_books_the_result(db):
    PA.take(db, sig(), SPEC, 1.0, "trend up"); PA.take(db, sig(), SPEC, 1.0, "trend up")
    j = db.q("SELECT * FROM journal")
    assert len(j) == 1 and j[0]["lots"] == 0.05 and j[0]["r"] is None                 # $52 at $1,000 a lot, rounded down, once
    assert PA.finish(db, sig(), SPEC, "loss", -1.02, 4000.1, "Stopped out.") == (-51.0, 5149.0)
    assert PA.finish(db, sig(), SPEC, "win", 2.0, 4000.1, "again") is None            # a result is booked once
    s = PA.state(db)
    assert (s["balance"], s["trades"], s["open"]) == (5149.0, 1, 0) and "Lesson: Stopped out." in db.q("SELECT notes FROM journal")[0]["notes"]


def test_says_why_it_did_not_take_a_setup(db):
    PA.take(db, sig("big", stop=3000.0, risk=1000.0), SPEC, 1.0, "")
    PA.take(db, sig("late", recorded_late=True), SPEC, 1.0, "")
    PA.take(db, sig("whole", stop=3950.0, risk=50.0), SPEC, 1.0, "")                   # 0.01 lots cannot be halved
    PA.take(db, sig("gone"), SPEC, 1.0, ""); PA.finish(db, sig("gone"), SPEC, "expired", 0.0, float("nan"), "")
    notes = [j["notes"] for j in db.q("SELECT notes FROM journal ORDER BY n")]
    assert ["risks" in notes[0], "was off" in notes[1], "too small" in notes[2], "ran away" in notes[3]] == [True] * 4
    assert PA.state(db)["skipped"] == 4 and PA.state(db)["balance"] == 5200


def test_practice_trades_stay_and_are_kept_apart_from_yours(db):
    PA.take(db, sig(), SPEC, 1.0, ""); PA.finish(db, sig(), SPEC, "loss", -1.0, 4000.0, "")
    with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
        db.x("DELETE FROM journal")
    db.x("INSERT INTO journal(created,t,symbol,dir,account,r) VALUES(0,1800000000,?,1,'demo',2.0)", GOLD)
    v = J.view(db)
    assert v["summary"]["n"] == 1 and v["summary"]["avg"] == 2.0 and v["practice"][0]["summary"]["avg"] == -1.0
    assert J.track(db, "auto", GOLD)["summary"]["n"] == 1


def test_a_live_setup_is_followed_to_the_end_and_a_playback_is_not(db):
    said = []
    m = types.SimpleNamespace(specs={GOLD: SPEC}, m1=lambda *a, **k: None)
    e = LV.Live(m, db, types.SimpleNamespace(send=lambda k, t, *a, **q: said.append(t), mode="practice"), None, lambda: dict(balance=5200, risk_pct=1.0, tz="Asia/Kuala_Lumpur", grade_b=True))
    assert "took it, 0.05 lots" in e._practice_in(sig(), "trend up")
    out = e._practice_out(sig(), dict(status="win", r=2.0, fill=4000.0, best=2.1, exit_t=1_800_003_600), None)
    assert out == "\nPractice account: +$100.00, now $5,300.00."
    e.kind = "practice"
    assert e._practice_in(sig("b"), "") == "" and len(db.q("SELECT 1 FROM journal")) == 1


def test_noise_rule_cannot_see_the_future():
    rng = np.random.default_rng(5)
    for q in range(60):
        c = 100 * np.exp(np.cumsum(rng.normal(0, 6e-4, 390)))[None]
        x = dict(o=np.r_[100, c[0, :-1]][None], h=c * 1.0002, l=c * 0.9998, c=c, v=np.ones_like(c), sp=c * 0)
        s = np.sqrt(np.arange(390) + 1)[None] * 3e-4
        cut = int(rng.integers(60, 380))
        y = {k: v.copy() for k, v in x.items()}
        for k in "ohlc":
            y[k][0, cut + 1:] = c[0, cut] * rng.choice([0.9, 1.1])
        f = lambda z: [(g, a) for g, a, _ in NO.noise(z, 0, 389, 100.0, s) if a <= cut + 1]
        assert f(x) == f(y)


# ---------------------------------------------------------------- noise area, live
NSPEC = dict(CONTRACT[NAS])


@pytest.fixture(scope="module")
def nas():
    if not store.path(NAS, "mt5").exists():
        pytest.skip("price history not downloaded")
    t0 = int(np.datetime64("2025-01-02", "s").astype(np.int64))
    return store.load_m1(NAS, "mt5", start=t0, end=t0 + 90 * 86400)


def feed(db, nas, lo, hi, skip=lambda t: False):
    """Minute by minute, seeing only closed minutes, as live does."""
    now = [0]
    m = types.SimpleNamespace(m1=lambda s, start=None, end=None: (lambda k: {q: v[k] for q, v in nas.items()})((nas["t"] >= (start or 0)) & (nas["tc"] <= now[0])))
    k = (nas["tc"] > lo) & (nas["tc"] <= hi)
    w = to_wall(nas["tc"][k], NY) % 86400 // 60
    for t in nas["tc"][k][(w >= 595) & (w < 975) & ((w % 30 < 3) | (w >= 958))]:        # decisions fall just after each half hour
        now[0] = int(t) + 3
        if not skip(now[0]):
            PA.noise(db, m, now[0], 1.0, NSPEC)


def test_noise_live_equals_the_past_test(tmp_path, nas):
    db = DB(tmp_path / "n.db"); PA.begin(db, 100000)
    db.set("practice_noise", dict(start=100000.0, started=0))
    hi = int(nas["tc"][-1]); lo = hi - 14 * 86400
    feed(db, nas, lo, hi)
    x, last, t0 = NO.days(nas)
    sig, slip, want = NO.normal(x), NO.slippage(NAS, x), []
    for i in np.flatnonzero(t0 > lo):
        for g, a, b in NO.noise(x, i, last[i], x["c"][i - 1, last[i - 1]], sig):
            e, q = NO.fills(x, i, last[i], g, a, b)
            want.append((int(t0[i] + 60 * a), g, round(float((q - e) * g - 2 * slip[i]) / float(sig[i][-1] * x["o"][i, 0]), 2)))
    got = [(j["t"], j["dir"], round(j["r"], 2)) for j in db.q("SELECT * FROM journal ORDER BY t")]
    assert len(want) >= 5 and [g[:2] for g in got] == [w[:2] for w in want]
    assert np.allclose([g[2] for g in got], [w[2] for w in want], atol=0.011)
    assert PA.summary_text(db, lo).startswith("PRACTICE ACCOUNTS") and PA.summary_text(db, hi + 1) is None


def test_noise_never_books_an_entry_it_missed(tmp_path, nas):
    db = DB(tmp_path / "n.db"); PA.begin(db, 100000)
    db.set("practice_noise", dict(start=100000.0, started=0))
    hi = int(nas["tc"][-1]); lo = hi - 14 * 86400
    feed(db, nas, lo, hi, skip=lambda t: int(to_wall([t], NY)[0]) % 86400 // 60 < 959)    # the laptop only wakes up at the end of each day
    rows = db.q("SELECT * FROM journal")
    assert rows and all(j["r"] is None and not j["lots"] and "was off" in j["notes"] for j in rows)
    assert PA.state(db, "noise")["balance"] == 100000


def test_today_page_says_what_to_do(db):
    from server import today as TD
    st = lambda s: dict(state=s)
    x = dict(symbol=GOLD, dir=1, grade="B")
    assert TD.headline(st("live"), [])[2] == "calm" and TD.headline(st("disconnected"), [x])[2] == "warn"       # never points at a signal without prices
    assert "Gold buy" in TD.headline(st("live"), [x])[1] and "Unproven" in TD.headline(st("live"), [x])[1]
    PA.take(db, sig(), SPEC, 1.0, ""); PA.finish(db, sig(), SPEC, "loss", -1.0, 4000.0, "")
    v = TD.view(db, None, st("live"), [], [dict(t=50, name="old")], "failed", 100, 40)
    a = v["accounts"]
    assert [q["key"] for q in a] == ["auto", "noise"] and a[0]["line"][-1][1] == a[0]["balance"] == 5150.0 and a[1]["trades"] == 0
    assert v["news"] is None and len(v["notes"]) == 2 and v["recent"][0]["r"] == -1.0
