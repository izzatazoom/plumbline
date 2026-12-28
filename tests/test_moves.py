"""Sudden moves: found on closed candles only, not repeated endlessly, and explained without pretending to know."""
import numpy as np
from engine import headlines as H, moves as M
from engine.config import CONTRACT, GOLD
from server import alerts as A


def frame(jump=0.0, minutes=25 * 1440, seed=1):
    t = 1_790_000_000 // 60 * 60 + np.arange(minutes) * 60
    c = 3600 + np.cumsum(np.random.default_rng(seed).normal(0, 0.3, minutes))
    c[-10:] += np.linspace(jump / 10, jump, 10)
    return dict(t=t, tc=t + 60, c=c)


def test_calm_market_is_silent_and_a_crash_is_not():
    assert M.check(GOLD, frame()) is None
    x = M.check(GOLD, frame(-60))
    assert x and x["change"] < -40 and x["times"] >= M.TIMES[GOLD] and x["pct"] < -1


def test_the_future_cannot_change_a_warning():
    f = frame(-60)
    more = {k: np.r_[v, v[-1] + (60 if k != "c" else 500) * np.arange(1, 31)] for k, v in f.items()}
    assert M.check(GOLD, {k: v[:len(f["t"])] for k, v in more.items()}) == M.check(GOLD, f)


def test_no_repeat_unless_it_grows_or_turns():
    f = frame(-60)
    x = M.check(GOLD, f)
    ago = {**x, "t": x["t"] - 600}
    assert M.check(GOLD, f, ago) is None
    assert M.check(GOLD, f, {**ago, "change": x["change"] / 2})
    assert M.check(GOLD, f, {**ago, "change": -x["change"]})
    assert M.check(GOLD, f, {**ago, "t": x["t"] - 7200})


def test_a_weekend_gap_is_not_a_fifteen_minute_move():
    f = frame(-60)
    f["t"][-5:] += 2 * 86400; f["tc"][-5:] += 2 * 86400
    assert M.check(GOLD, f) is None


def test_headlines_are_relevant_recent_and_harmless():
    now = 1_798_441_000
    item = lambda title, when, src="Reuters": f"<item><title>{title}</title><pubDate>{when}</pubDate><source>{src}</source></item>"
    xml = ("<rss><channel>" + item("Gold drops as Fed bets lift dollar - Reuters", "Mon, 28 Dec 2026 06:30:00 GMT")
           + item("Gold rates today in Delhi 22K", "Mon, 28 Dec 2026 06:40:00 GMT") + item("Football results", "Mon, 28 Dec 2026 06:40:00 GMT")
           + item("Gold sinks on war news", "Sun, 27 Dec 2026 06:40:00 GMT") + item("Gold tumbles &lt;b&gt;now&lt;/b&gt; https://bad.example/x", "Mon, 28 Dec 2026 06:35:00 GMT")
           + item("Gold from the future", "Tue, 29 Dec 2026 06:35:00 GMT") + "</channel></rss>").encode()
    got = [r["title"] for r in H.pick(H.parse(xml, now), GOLD, now)]
    assert got == ["Gold tumbles now", "Gold drops as Fed bets lift dollar"]


def test_warning_never_claims_to_know_why():
    x = M.check(GOLD, frame(-60))
    say = lambda ev, heads, ok, dirs=(): A.move_text(x, CONTRACT[GOLD], ev, heads, ok, set(dirs), "Asia/Kuala_Lumpur")
    a = say([dict(t=x["t"], name="Inflation (CPI)")], [dict(t=x["t"], title="Gold drops", source="Reuters")], True, [1])
    assert a.startswith("BIG MOVE: GOLD DOWN") and "not proven" in a and "Inflation (CPI)" in a and "not a trade signal" in a and "stop loss where it is" in a
    assert "could not be read" in say([], [], False) and "No matching news" in say([], [], True) and "open signal" not in say([], [], True, [-1])
