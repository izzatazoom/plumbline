import re
from pathlib import Path
import numpy as np, pytest
from engine import trade as TR, news, sessions as S, pipeline as P
from engine.config import CONTRACT, GOLD, NAS, ROOT
from engine.data.store import resample, bucket
from engine.timeutil import NY, LDN, to_wall, wall_to_utc, server_time, server_to_utc

U = lambda s: int(np.datetime64(s, "s").astype(np.int64))
at = lambda s, tz: int(wall_to_utc([U(s)], tz)[0])


# ---------- time zones
def test_server_time_follows_new_york_daylight_saving():
    assert server_time([U("2024-01-10T22:00")])[0] == U("2024-01-11T00:00")     # winter: UTC+2
    assert server_time([U("2024-07-10T21:00")])[0] == U("2024-07-11T00:00")     # summer: UTC+3
    assert server_time([U("2024-03-20T21:00")])[0] == U("2024-03-21T00:00")     # US changed, Europe not yet
    t = np.arange(U("2023-01-01"), U("2025-01-01"), 3600)
    ok = np.abs(server_to_utc(server_time(t)) - t)
    assert (ok == 0).mean() > 0.999 and ok.max() <= 3600                          # only the repeated autumn hour differs


def test_daily_candle_opens_at_5pm_new_york(fake):
    d = resample(fake, "D1")
    w = to_wall(d["t"], NY)
    assert ((w % 86400) == 17 * 3600).all()
    assert (d["tc"] > d["t"]).all() and (d["t"][1:] >= d["tc"][:-1]).all()


def test_sessions_move_with_local_clocks():
    for day in ("2024-01-10", "2024-07-10"):
        assert S.label([at(day + "T09:30", NY)])[0] == S.NEWYORK
        assert S.label([at(day + "T09:29", NY)])[0] == S.LONDON
        assert S.label([at(day + "T08:00", LDN)])[0] == S.LONDON
        assert S.label([at(day + "T07:59", LDN)])[0] != S.LONDON


def test_histdata_stamps_are_new_york_time():
    """Jobs-report spikes land at 08:30 New York in summer and winter once converted."""
    from engine.data import store
    if not store.path(GOLD, "histdata").exists():
        pytest.skip("no data")
    m = store.load_m1(GOLD, start=U("2018-01-01"), end=U("2024-01-01"))
    w = to_wall(m["t"], NY)
    for months in ((12, 1, 2), (6, 7, 8)):
        d = (w // 86400)
        dt = d.astype("datetime64[D]")
        mon = dt.astype("datetime64[M]").astype(int) % 12 + 1
        dom = (dt - dt.astype("datetime64[M]")).astype(int) + 1
        k = np.isin(mon, months) & (dom <= 7) & ((d + 3) % 7 == 4)
        mins = (w[k] % 86400) // 60
        sel = (mins >= 420) & (mins < 630)
        s = np.bincount(mins[sel], weights=(m["h"] - m["l"])[k][sel], minlength=1440)
        assert s.argmax() == 510


# ---------- resampling
def test_resample_matches_by_hand(fake):
    b, e = bucket(fake["t"], "M15")
    f = resample(fake, "M15")
    k = 500
    i = b == f["t"][k]
    assert f["o"][k] == fake["o"][i][0] and f["c"][k] == fake["c"][i][-1]
    assert f["h"][k] == fake["h"][i].max() and f["l"][k] == fake["l"][i].min() and f["v"][k] == fake["v"][i].sum()


# ---------- trade outcomes
def path(prices, sp=0.0):
    p = np.array(prices, float)                     # rows of o h l c
    t = U("2024-01-10T10:00") + 60 * np.arange(len(p))
    return dict(t=t, tc=t + 60, o=p[:, 0], h=p[:, 1], l=p[:, 2], c=p[:, 3], sp=np.full(len(p), sp))


def go(rows, d=1, plan="two", sp=0.0, slip=0.0, comm=0.0, dist=1.0):
    m = path([[100, 100, 100, 100]] + rows, sp)
    ts = m["tc"][:1]
    x = TR.outcomes(m, ts, [100.0], [d], [dist], [U("2024-01-10T21:10")], TR.Cost(sp or 0.0001, slip, comm, delay=0), plan)
    return {k: v[0] for k, v in x.items()}


def test_stop_and_target_in_one_candle_is_a_loss():
    x = go([[100, 105, 98, 104]])
    assert x["status"] == TR.LOSS and x["r"] == pytest.approx(-1)


def test_two_targets_average_2r():
    x = go([[100, 100.5, 99.5, 100.4], [100.4, 101.2, 100.3, 101.1], [101.1, 103.2, 101, 103]])
    assert x["status"] == TR.WIN and x["r"] == pytest.approx(2.0)


def test_protected_half_exits_at_entry():
    x = go([[100, 101.2, 99.9, 101.1], [101.1, 101.2, 99.9, 100]])
    assert x["status"] == TR.BE and x["r"] == pytest.approx(0.5)


def test_single_exit_and_short():
    assert go([[100, 102.1, 99.5, 102]], plan="one")["r"] == pytest.approx(2)
    assert go([[100, 100.5, 97.9, 98]], d=-1, plan="one")["r"] == pytest.approx(2)


def test_gap_through_stop_costs_more_than_1r():
    assert go([[100, 100.2, 99.8, 100], [97, 97.5, 96, 97]])["r"] == pytest.approx(-3)


def test_costs_always_hurt():
    base = go([[100, 100.5, 98, 98.5]])["r"]
    assert go([[100, 100.5, 98, 98.5]], slip=0.1)["r"] < base
    assert go([[100, 100.5, 98, 98.5]], comm=0.1)["r"] < base
    rows = [[100, 101.05, 99.9, 101], [101, 103.05, 100.9, 103], [103, 103, 98, 98]]
    assert go(rows, sp=0.2)["r"] < go(rows)["r"]


def test_too_late_is_skipped():
    x = go([[100.5, 101, 100.4, 100.9]])
    assert x["status"] == TR.EXPIRED and x["r"] == 0


def test_flat_before_the_day_ends():
    rows = [[100, 100.1, 99.9, 100]] * 700
    x = go(rows)
    assert x["status"] == TR.TIMED and x["exit_t"] <= U("2024-01-10T21:10")


def test_one_trade_at_a_time_and_daily_reset():
    k = TR.one_at_a_time(np.array([10, 20, 60, 110]), np.array([1, 1, 1, 2]), np.array([50, 0, 100, 120]), np.array([1, 1, 1, 1]))
    assert k.tolist() == [True, False, True, True]


# ---------- lot size
def test_lot_size_rounds_down_and_never_exceeds_budget():
    g = CONTRACT[GOLD]
    rng = np.random.default_rng(0)
    for _ in range(500):
        bal, dist = rng.uniform(50, 50000), rng.uniform(0.5, 40)
        x = TR.size(2000, 2000 - dist, g, bal, 1.0)
        assert abs(round(x["lots"] / g["lot_step"]) * g["lot_step"] - x["lots"]) < 1e-9
        if x["fits"]:
            assert x["risk_usd"] <= bal * 0.01 + 0.006
            assert TR.size(2000, 2000 - dist, g, bal, 1.0)["lots"] + g["lot_step"] > bal * .01 / (dist * 100 + 7) - 1e-9
        else:
            assert x["lots"] == g["min_lot"] and x["risk_usd"] > bal * 0.01 - 0.006 and x["need_balance"] > bal * .99


def test_hundred_dollar_gold_example():
    x = TR.size(4500, 4495, CONTRACT[GOLD], 100, 1)
    assert not x["fits"] and x["lots"] == 0.01 and 5.0 <= x["risk_usd"] <= 5.1 and not x["can_split"]


# ---------- grades
def test_grade_table():
    d = np.ones(1, int)
    def g(*v):
        return P.GRADES[int(P.grade(np.array([v], np.int8), list(P.GROUPS), d)[0][0])]
    assert g(1, 1, 1, 1, 1, 1) == "A+" and g(1, 1, 1, 1, 9, 9) == "A+"
    assert g(1, 1, 1, 1, 0, 9) == "A" and g(1, 1, 1, 1, 1, -1) == "A"
    assert g(1, 1, 1, 9, 9, 9) == "B" and g(1, 1, 1, 0, 0, 9) == "B" and g(1, 1, 1, 1, 0, 0) == "B"
    assert g(1, 1, 1, 0, 0, 0) == "" and g(1, 1, 9, 9, 9, 9) == ""


def test_watching_only_groups_do_not_count():
    v = np.array([[1, 1, 1, -1, -1, -1]], np.int8)
    assert P.grade(v, ["trend", "momentum", "smart"], np.ones(1, int))[0][0] == 1


# ---------- news
def test_news_pause_window():
    e = np.array([10000])
    assert news.paused([10000 - 1800, 10000 + 1800, 10000 - 1801, 10000 + 1801], e).tolist() == [True, True, False, False]


def test_news_names():
    assert news.classify("Non-Farm Employment Change")[0] == "Jobs report"
    assert news.classify("ADP Non-Farm Employment Change") is None
    assert news.classify("Crude Oil Inventories") is None


# ---------- rule 7
def test_no_order_code_anywhere():
    bad = re.compile(r"order_send|order_check|TRADE_ACTION|ORDER_TYPE_|positions_close|\.Buy\(|\.Sell\(|OrderSend")
    for p in [*ROOT.glob("engine/**/*.py"), *ROOT.glob("server/**/*.py"), *ROOT.glob("scripts/*.*"), *(ROOT / "web/src").glob("**/*.ts*")]:
        assert not bad.search(p.read_text(encoding="utf8")), p
