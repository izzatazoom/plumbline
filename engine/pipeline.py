"""The one signal engine. Backtest, live, track record and replay all call these functions.

features()  -> every indicator and method vote for each closed candle
decide()    -> group votes, grade, direction, stop and block reasons for each candle
signals()   -> the actual signal list (one open trade at a time, reset every trading day)
"""
from dataclasses import dataclass, field, asdict
import hashlib, json
import numpy as np
from numba import njit
from . import indicators as ta
from . import sessions as S
from .config import CONTRACT, TF_MIN, GOLD, NAS, SLIPPAGE
from .data.store import resample
from .news import paused
from .timeutil import NY, server_time, to_wall
from . import trade as TR

NA = 9
GROUPS = ("trend", "momentum", "smart", "liquidity", "volume", "related")
GROUP_NAMES = dict(trend="Trend", momentum="Momentum", smart="Smart money", liquidity="Liquidity",
                   volume="Volume", related="Related markets")
# method -> (group, style, plain name). style: "trend" methods get double weight in trends, "bounce" methods in ranges.
METHODS = {
    "t_ema": ("trend", "trend", "Moving averages"),
    "t_adx": ("trend", "trend", "Trend strength (ADX)"),
    "t_htf": ("trend", "trend", "Higher-timeframe direction"),
    "t_line": ("trend", "trend", "Trend line"),
    "t_orb": ("trend", "trend", "Opening range breakout"),
    "m_rsi": ("momentum", "trend", "RSI"),
    "m_macd": ("momentum", "trend", "MACD"),
    "m_stoch": ("momentum", "bounce", "Stochastic turn"),
    "m_div": ("momentum", "bounce", "RSI divergence"),
    "m_noise": ("momentum", "trend", "Break of the day's normal range"),
    "s_bos": ("smart", "trend", "Structure break"),
    "s_ob": ("smart", "bounce", "Order block"),
    "s_fvg": ("smart", "bounce", "Fair value gap"),
    "l_day": ("liquidity", "bounce", "Sweep of yesterday's high/low"),
    "l_sess": ("liquidity", "bounce", "Sweep of last session's high/low"),
    "l_eq": ("liquidity", "bounce", "Sweep of equal highs/lows"),
    "v_vwap": ("volume", "trend", "VWAP side"),
    "v_rvol": ("volume", "trend", "Unusual tick volume"),
    "v_prof": ("volume", "trend", "Outside yesterday's value area"),
    "r_usd": ("related", "trend", "US dollar"),
    "r_yield": ("related", "trend", "US 10-year yield"),
    "r_tech": ("related", "trend", "Apple and Nvidia"),
}
MARKET_METHODS = {GOLD: [m for m in METHODS if m != "r_tech"], NAS: [m for m in METHODS if m != "r_usd"]}
REGIMES = {0: "Sideways", 1: "Trending", 2: "Unusually volatile"}
GRADES = {0: "", 1: "B", 2: "A", 3: "A+"}


@dataclass
class Preset:
    symbol: str
    tf: str = "M15"
    methods: dict = field(default_factory=dict)      # group -> methods that vote
    counted: list = field(default_factory=list)      # groups that count towards the grade
    stop_floor: float = 1.5                          # smallest stop, in ATR
    stop_max: float = 4.0                            # structure further away than this: no signal
    plan: str = "two"                                # "two" = half at 1R, rest at t2. "one" = all at 2R
    t2: float = 3.0
    confirm: str = "either"                          # H1/H4 confirmation: "either" or "both"
    news_min: int = 30
    verdict: str = "Unproven"

    def __post_init__(self):
        for g in GROUPS:
            if g not in self.methods or not self.methods[g]:
                self.methods[g] = [m for m in MARKET_METHODS[self.symbol] if METHODS[m][0] == g]

    def version(self):
        d = asdict(self)
        d.pop("verdict")
        return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:10]

    def to_json(self):
        return asdict(self)


@njit(cache=True)
def _run_state(x, keep):
    """Hold a one-candle event for `keep` candles."""
    out, v, t = np.zeros(len(x), np.int8), 0, -10**9
    for i in range(len(x)):
        if x[i] != 0:
            v, t = x[i], i
        if i - t < keep:
            out[i] = v
    return out


@njit(cache=True)
def _divergence(l, h, r, H1, H2, L1, L2):
    """Price makes a new swing extreme but RSI does not. Fires on the candle that confirms the swing."""
    n = len(l)
    out = np.zeros(n, np.int8)
    for i in range(1, n):
        a, b = L1[i], L2[i]
        if a != L1[i - 1] and b >= 0 and a - b < 60 and l[a] < l[b] and r[a] > r[b] + 2 and r[b] < 40:
            out[i] = 1
        a, b = H1[i], H2[i]
        if a != H1[i - 1] and b >= 0 and a - b < 60 and h[a] > h[b] and r[a] < r[b] - 2 and r[b] > 60:
            out[i] = -1
    return out


@njit(cache=True)
def _line(h, l, c, H1, H2, L1, L2, a):
    out = np.zeros(len(c), np.int8)
    for i in range(len(c)):
        p, q, r, s = L1[i], L2[i], H1[i], H2[i]
        up = dn = False
        if q >= 0 and l[p] > l[q]:
            y = l[p] + (l[p] - l[q]) / (p - q) * (i - p)
            up = c[i] > y and c[i] - y < 6 * a[i]
        if s >= 0 and h[r] < h[s]:
            y = h[r] + (h[r] - h[s]) / (r - s) * (i - r)
            dn = c[i] < y and y - c[i] < 6 * a[i]
        out[i] = int(up) - int(dn)
    return out


def _sgn(x):
    return np.where(np.isfinite(x), np.sign(np.nan_to_num(x)), 0).astype(np.int8)


def features(symbol, tf, m1, related):
    f = dict(resample(m1, tf))
    # The newest candle may still be forming: keep only candles whose close time has been reached by the data.
    n = int(np.searchsorted(f["tc"], m1["tc"][-1], side="right"))
    f = {k: a[:n] for k, a in f.items()}
    t, tc, o, h, l, c, v = (f[k] for k in ("t", "tc", "o", "h", "l", "c", "v"))
    f.update(symbol=symbol, tf=tf, n=n)
    a = f["atr"] = ta.atr(h, l, c, 14)
    day = f["day"] = server_time(t) // 86400
    ny = to_wall(t, NY)
    slot = ((ny % 86400) // (TF_MIN[tf] * 60)).astype(np.int64)
    nslot = 1440 // TF_MIN[tf] + 1
    sid, kind, start = S.session_ids(t)
    f["session"], f["session_close"] = kind, S.label(tc)
    V = f["votes"] = {}

    # --- higher timeframes, closed candles only ---
    hi = {k: resample(m1, k) for k in ("H1", "H4", "D1", "W1", "MN")}
    def ht(k, arr):
        return ta.asof(hi[k]["tc"], arr, tc)
    dirs = {}
    for k, w in (("H1", 50), ("H4", 30), ("D1", 20), ("W1", 10), ("MN", 6)):
        dirs[k] = _sgn(ht(k, hi[k]["c"] - ta.sma(hi[k]["c"], w)))
    f["dirs"] = dirs
    score = dirs["MN"].astype(int) + dirs["W1"] + dirs["D1"]
    f["big"] = np.where(np.abs(score) >= 1, np.sign(score), 0).astype(np.int8)

    # --- key levels ---
    d1, w1 = hi["D1"], hi["W1"]
    lv = f["levels"] = dict(pdh=ht("D1", d1["h"]), pdl=ht("D1", d1["l"]), pwh=ht("W1", w1["h"]), pwl=ht("W1", w1["l"]))
    lv["sh"], lv["sl"], f["sess_from"] = ta.last_session_range(sid, kind, h, l)

    # --- trend ---
    e20, e50 = ta.ema(c, 20), ta.ema(c, 50)
    f["ema20"], f["ema50"] = e20, e50
    V["t_ema"] = np.where((e20 > e50) & (c > e50), 1, np.where((e20 < e50) & (c < e50), -1, 0)).astype(np.int8)
    ax, axd = ta.adx(h, l, c, 14)
    f["adx"] = ax
    V["t_adx"] = np.where(ax > 22, axd, 0).astype(np.int8)
    V["t_htf"] = np.where(dirs["H1"] == dirs["H4"], dirs["H1"], 0).astype(np.int8)
    K = 3
    H1, H2, L1, L2 = ta.swings(h, l, K)
    f["swings"] = (H1, H2, L1, L2)
    V["t_line"] = _line(h, l, c, H1, H2, L1, L2, a)
    oh, ol = ta.opening_range(sid, start, tc, h, l, max(30, TF_MIN[tf]))
    f["or_hi"], f["or_lo"] = oh, ol
    V["t_orb"] = np.where(np.isnan(oh), NA, np.where(c > oh, 1, np.where(c < ol, -1, 0))).astype(np.int8)

    # --- momentum ---
    r = f["rsi"] = ta.rsi(c, 14)
    V["m_rsi"] = np.where(r > 55, 1, np.where(r < 45, -1, 0)).astype(np.int8)
    mac = ta.ema(c, 12) - ta.ema(c, 26)
    hist = mac - ta.ema(mac, 9)
    ph = np.r_[np.nan, hist[:-1]]
    f["macd_hist"] = hist
    V["m_macd"] = np.where((hist > 0) & (hist > ph), 1, np.where((hist < 0) & (hist < ph), -1, 0)).astype(np.int8)
    st = f["stoch"] = ta.stoch(h, l, c, 14)
    ps = np.r_[np.nan, st[:-1]]
    V["m_stoch"] = _run_state(np.where((ps < 20) & (st >= 20), 1, np.where((ps > 80) & (st <= 80), -1, 0)).astype(np.int8), 4)
    V["m_div"] = _run_state(_divergence(l, h, r, H1, H2, L1, L2), 6)
    act = kind == S.NEWYORK
    nu, nd = ta.noise_area(day, slot, o, c, act, nslot, 14)
    f["noise_hi"], f["noise_lo"] = nu, nd
    V["m_noise"] = np.where(np.isnan(nu), NA, np.where(c > nu, 1, np.where(c < nd, -1, 0))).astype(np.int8)

    # --- smart money ---
    brk, trd, knd, last, ref, obb, obs, obbk, obsk = ta.structure(o, h, l, c, H1, L1, 15)
    f["structure"] = dict(brk=brk, trend=trd, kind=knd, last=last, ref=ref)
    V["s_bos"] = np.where(np.arange(n) - last <= 24, trd, 0).astype(np.int8)
    up, upz = ta.retest(o, h, l, c, obb, obbk, True, 0, 0, l, h, 4)
    dn, dnz = ta.retest(o, h, l, c, obs, obsk, False, 0, 0, l, h, 4)
    V["s_ob"] = (up + dn).astype(np.int8)
    f["ob"] = (np.where(up != 0, upz, np.where(dn != 0, dnz, -1)), obb, obs)
    gb, gs = ta.gaps(h, l, c, a, 0.25, 100)
    ub, ubz = ta.retest(o, h, l, c, gb, gb, True, -2, 0, h, l, 4)
    us, usz = ta.retest(o, h, l, c, gs, gs, False, 0, -2, h, l, 4)
    V["s_fvg"] = (ub + us).astype(np.int8)
    f["fvg"] = np.where(ub != 0, ubz, np.where(us != 0, usz, -1))

    # --- liquidity ---
    f["sweep"] = {}
    eqh = np.where((H2 >= 0) & (np.abs(h[H1] - h[H2]) < 0.15 * a), np.maximum(h[H1], h[H2]), np.nan)
    eql = np.where((L2 >= 0) & (np.abs(l[L1] - l[L2]) < 0.15 * a), np.minimum(l[L1], l[L2]), np.nan)
    for m, x, y in (("l_day", lv["pdh"], lv["pdl"]), ("l_sess", lv["sh"], lv["sl"]), ("l_eq", eqh, eql)):
        x = np.where(np.isfinite(x), x, np.nan)
        y = np.where(np.isfinite(y), y, np.nan)
        V[m], at = ta.sweep(h, l, c, x, y, 6)
        f["sweep"][m] = (at, x, y)

    # --- volume (tick volume, not traded volume) ---
    vw = f["vwap"] = ta.day_vwap(day, h, l, c, v)
    novol = np.isnan(v)
    V["v_vwap"] = np.where(novol | np.isnan(vw), NA, np.sign(np.nan_to_num(c - vw))).astype(np.int8)
    rv = f["rvol"] = ta.rel_volume(slot, v, nslot, 20)
    body = np.where(np.abs(c - o) > 0.5 * (h - l), np.sign(c - o), 0)
    V["v_rvol"] = np.where(novol | np.isnan(rv), NA, _run_state(np.where(np.nan_to_num(rv) > 1.5, body, 0).astype(np.int8), 3)).astype(np.int8)
    vh, vl, pc = ta.value_area(day, h, l, c, v, 40)
    f["va"] = (vh, vl, pc)
    V["v_prof"] = np.where(np.isnan(vh), NA, np.where(c > vh, 1, np.where(c < vl, -1, 0))).astype(np.int8)

    # --- related markets: unavailable when old or when that market is shut ---
    nyc = to_wall(tc, NY)
    mm = (nyc % 86400) // 60
    def daily(key, w, open_, close_):
        d = related.get(key)
        if d is None or len(d["c"]) < w + 1:
            return np.full(n, NA, np.int8)
        x = _sgn(ta.asof(d["tc"], d["c"] - ta.sma(d["c"], w), tc))
        k = ta.asof_index(d["tc"], tc)
        age = np.where(k >= 0, tc - d["tc"][np.maximum(k, 0)], 10**9)
        return np.where((age <= 4.5 * 86400) & (mm >= open_) & (mm <= close_) & (x != 0), x, NA).astype(np.int8)
    y = daily("TNX", 5, 3 * 60, 17 * 60)
    V["r_yield"] = np.where(y == NA, NA, -y).astype(np.int8)
    if symbol == GOLD:
        u = related.get("USDX")
        if u is None or len(u["t"]) < 10000:
            V["r_usd"] = np.full(n, NA, np.int8)
        else:
            q = resample(u, "M15")
            x = _sgn(ta.asof(q["tc"], ta.ema(q["c"], 20) - ta.ema(q["c"], 50), tc))
            k = ta.asof_index(u["tc"], tc)
            age = np.where(k >= 0, tc - u["tc"][np.maximum(k, 0)], 10**9)
            V["r_usd"] = np.where((age <= 1800) & (x != 0), -x, NA).astype(np.int8)
    else:
        p, q = daily("AAPL", 10, 570, 960), daily("NVDA", 10, 570, 960)
        V["r_tech"] = np.where((p == NA) | (q == NA), NA, np.where(p == q, p, 0)).astype(np.int8)

    # --- market type ---
    er = ta.efficiency(c, 40)
    calm = ta.sma(np.nan_to_num(a), 400 if n > 800 else 50)
    f["calm"] = calm
    f["regime"] = np.where(a > 1.8 * calm, 2, np.where((ax > 22) & (er > 0.25), 1, 0)).astype(np.int8)
    # structural stop distance: beyond the extreme of the last 10 candles plus a small buffer
    f["low10"], f["high10"] = _roll(l, h, 10)
    return f


@njit(cache=True)
def _roll(l, h, n):
    a, b = np.empty(len(l)), np.empty(len(l))
    for i in range(len(l)):
        x, y = np.inf, -np.inf
        for j in range(max(0, i - n + 1), i + 1):
            x, y = min(x, l[j]), max(y, h[j])
        a[i], b[i] = x, y
    return a, b


def group_votes(f, preset):
    """One vote per group: +1 buy, -1 sell, 0 neutral, 9 unavailable."""
    out = np.empty((f["n"], len(GROUPS)), np.int8)
    reg = f["regime"]
    for g, name in enumerate(GROUPS):
        s, seen = np.zeros(f["n"], int), np.zeros(f["n"], bool)
        for m in preset.methods[name]:
            x = f["votes"][m]
            ok = x != NA
            w = np.where(reg == 1, 2 if METHODS[m][1] == "trend" else 1, np.where(reg == 0, 2 if METHODS[m][1] == "bounce" else 1, 1))
            s += np.where(ok, x * w, 0)
            seen |= ok
        out[:, g] = np.where(seen, np.sign(s), NA)
    return out


def grade(votes, counted, d):
    """Grade per candle for direction array d, before the key-level downgrade. Follows the table in the brief."""
    idx = [GROUPS.index(g) for g in counted]
    if not idx:
        return np.zeros(len(d), np.int8), np.zeros(len(d), int), np.zeros(len(d), int)
    x = votes[:, idx]
    avail = (x != NA).sum(1)
    agree = ((x == d[:, None]) & (d[:, None] != 0)).sum(1)
    g = np.where((agree == avail) & (agree >= 4), 3, np.where((agree == avail - 1) & (agree >= 4), 2,
        np.where((agree >= 3) & (agree > avail - agree), 1, 0)))
    return g.astype(np.int8), agree, avail


def stop_distance(f, d, floor):
    """Distance from the close to the stop: past recent structure, never closer than `floor` x ATR."""
    a, c = f["atr"], f["c"]
    s = np.where(d > 0, c - f["low10"], f["high10"] - c) + 0.2 * a
    return np.maximum(s, floor * a)


def spread_at(f):
    """Typical spread at the signal candle, used in the planned entry. Unknown -> NaN."""
    return f["sp"]


def ahead(f, d, risk):
    """Distance in R to the nearest key level in the way: (major, any)."""
    lv, c = f["levels"], f["c"]
    step = CONTRACT[f["symbol"]]["round_step"]
    def dist(x):
        z = (x - c) * d / risk
        return np.where(np.isfinite(z) & (z > 0.1), z, np.inf)
    major = np.minimum.reduce([dist(lv[k]) for k in ("pdh", "pdl", "pwh", "pwl")])
    rnd = np.where(d > 0, np.ceil(c / step) * step, np.floor(c / step) * step)
    return major, np.minimum.reduce([major, dist(lv["sh"]), dist(lv["sl"]), dist(rnd)])


def decide(f, preset, ev, direction=None):
    big = f["big"] if direction is None else direction
    votes = group_votes(f, preset)
    g, agree, avail = grade(votes, preset.counted, big)
    dist = stop_distance(f, big, preset.stop_floor)
    risk = dist + np.nan_to_num(f["sp"])
    major, near = ahead(f, big, risk)
    g2 = np.where(near < 1.0, np.maximum(g - 1, 0), g)
    h1, h4 = f["dirs"]["H1"] == big, f["dirs"]["H4"] == big
    conf = (h1 & h4) if preset.confirm == "both" else (h1 | h4)
    shape = (g2 >= 1) & (big != 0) & conf & (major >= 1.0) & (dist <= preset.stop_max * f["atr"]) & np.isfinite(dist)
    news = paused(f["tc"], ev, preset.news_min)
    time_ok = S.can_enter(f["tc"])
    d = np.where(shape, big, 0)
    fresh = shape & (d != np.r_[0, d[:-1]])
    return dict(votes=votes, raw_grade=g, grade=g2.astype(np.int8), agree=agree, avail=avail, dir=big, dist=dist,
                major=major, near=near, conf=conf, shape=shape, fresh=fresh, news=news, time_ok=time_ok,
                fire=fresh & time_ok & ~news)


def signals(f, dec, preset, m1, cost, since=0):
    """Final signal list with outcomes. One open trade at a time; each trading day starts clean."""
    i = np.flatnonzero(dec["fire"] & (f["tc"] >= since))
    if len(i) == 0:
        return []
    d = dec["dir"][i].astype(np.int64)
    out = TR.outcomes(m1, f["tc"][i], f["c"][i], d, dec["dist"][i], S.flat_time(f["t"][i]), cost, preset.plan, preset.t2)
    keep = TR.one_at_a_time(f["tc"][i], f["day"][i].astype(np.int64), out["exit_t"], out["status"])
    res = []
    for q in np.flatnonzero(keep):
        k = i[q]
        res.append(dict(id=f"{f['symbol']}-{f['tf']}-{int(f['tc'][k])}", symbol=f["symbol"], tf=f["tf"], t=int(f["tc"][k]),
                        bar=int(k), dir=int(d[q]), grade=GRADES[int(dec["grade"][k])], agree=int(dec["agree"][k]), avail=int(dec["avail"][k]),
                        votes=[int(x) for x in dec["votes"][k]], regime=int(f["regime"][k]), session=int(f["session_close"][k]),
                        entry=float(out["plan_entry"][q]), stop=float(out["stop"][q]), t1=float(out["t1"][q]), t2=float(out["t2"][q]),
                        risk=float(out["risk"][q]), plan=preset.plan, dist=float(dec["dist"][k]), atr=float(f["atr"][k]), close=float(f["c"][k]),
                        expires=int(f["tc"][k]) + expiry_seconds(f["tf"]), flat=int(S.flat_time(f["t"][k:k + 1])[0]),
                        limit=float(out["limit"][q]), version=preset.version(),
                        status=TR.STATUS[int(out["status"][q])], r=float(out["r"][q]), fill=float(out["fill"][q]),
                        t1_t=int(out["t1_t"][q]), exit_t=int(out["exit_t"][q]), best=float(out["mfe"][q])))
    return res


def expiry_seconds(tf):
    return min(3 * TF_MIN[tf], 60) * 60


def run(symbol, m1, related, ev, preset, cost, since=0):
    """Everything in one call: what live, replay and the final backtest use."""
    f = features(symbol, preset.tf, m1, related)
    dec = decide(f, preset, ev)
    return f, dec, signals(f, dec, preset, m1, cost, since)
