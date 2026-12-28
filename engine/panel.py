"""The panel: well-known published strategies each vote buy, sell or no view, and we count.

Every rule uses its common published settings. Nothing here was tuned on our prices (rules fixed 28 December 2026, before the test).
Daily rules use closed days only. The rest use closed 30-minute candles and the same code as the signal engine.
It informs. It never creates, blocks or changes a signal.
"""
import numpy as np
from numba import njit
from . import indicators as ta, sessions as S
from .config import GOLD

TF = "M30"
NA = 9
SHARE = 2 / 3        # a majority: at least two thirds of the strategies with a view agree...
VIEWS = 0.5          # ...and at least half of all strategies have a view
QUIET = 86400        # the same majority is news again only after a day without it

FAMILIES = {"trend": "Trend-following funds", "chart": "Classic chart indicators", "dip": "Dip buyers and rally sellers",
            "smart": "Smart money", "day": "Day traders", "other": "Other markets"}
# key -> (family, name, who or where it comes from, the rule in plain words)
STRATEGIES = {
    "mom12": ("trend", "12-month momentum", "Moskowitz, Ooi and Pedersen (AQR), 2012", "Buy if price is higher than a year ago, sell if lower"),
    "mom_mix": ("trend", "1, 3 and 12-month momentum", "Hurst, Ooi and Pedersen (AQR)", "Two of the three look-backs decide"),
    "golden": ("trend", "Golden cross", "Common 50 and 200-day rule", "Buy while the 50-day average is above the 200-day"),
    "faber": ("trend", "10-month average", "Meb Faber, 2007", "Buy while the month closed above its 10-month average, otherwise stay out"),
    "turtle20": ("trend", "Turtle system 1", "Turtle traders, 1980s", "Follow a 20-day breakout until a 10-day one the other way"),
    "turtle55": ("trend", "Turtle system 2", "Turtle traders, 1980s", "Follow a 55-day breakout until a 20-day one the other way"),
    "macd": ("chart", "MACD", "Gerald Appel", "Daily MACD (12, 26, 9) above or below its signal line"),
    "super": ("chart", "Supertrend", "Olivier Seban", "Daily Supertrend (10, 3) direction"),
    "ichi": ("chart", "Ichimoku cloud", "Goichi Hosoda", "Price beyond the daily cloud, with the fast line on the same side"),
    "adx": ("chart", "Trend strength (ADX)", "Welles Wilder", "Daily direction, only when ADX is above 25"),
    "rsi2": ("dip", "RSI(2)", "Larry Connors", "Buy a sharp dip above the 200-day average, sell a sharp rally below it"),
    "boll": ("dip", "Bollinger bands", "John Bollinger", "Bet on a return to the 20-day average after a close outside the bands"),
    "stoch": ("dip", "Stochastic turn", "George Lane", "Daily turn up from below 20, or down from above 80"),
    "s_bos": ("smart", "Structure break", "Smart money concepts", "Direction of the latest break of structure"),
    "s_ob": ("smart", "Order block", "Smart money concepts", "Price returned to an order block and held"),
    "s_fvg": ("smart", "Fair value gap", "Smart money concepts", "Price filled a gap and turned"),
    "l_day": ("smart", "Liquidity sweep", "Smart money concepts", "Price swept yesterday's high or low and came back"),
    "t_orb": ("day", "Opening range breakout", "Zarattini and Aziz, 2023 (simplified)", "Price is outside the session's first 30 minutes"),
    "m_noise": ("day", "Intraday momentum", "Zarattini, Aziz and Barbon, 2024", "Price left the day's normal range in New York hours"),
    "v_vwap": ("day", "VWAP side", "Common trading-desk benchmark", "Price is above or below the day's average traded price"),
    "v_prof": ("day", "Value area", "Market Profile, Peter Steidlmayer", "Price is outside yesterday's busiest area"),
    "t_ema": ("day", "20 and 50 averages", "Common intraday rule", "The 20 average is on the same side of the 50 as price"),
    "r_yield": ("other", "US 10-year yield", "Falling yields tend to help gold and Nasdaq", "Direction of yields, reversed"),
    "r_usd": ("other", "US dollar", "A weaker dollar tends to help gold", "Direction of the dollar, reversed"),
    "r_tech": ("other", "Apple and Nvidia", "The biggest shares pull the index", "Both shares point the same way"),
}


def members(symbol):
    return [k for k in STRATEGIES if k != ("r_tech" if symbol == GOLD else "r_usd")]


@njit(cache=True)
def _turtle(h, l, c, a, b):
    out, s = np.zeros(len(c), np.int8), 0
    for i in range(a, len(c)):
        if s > 0 and c[i] < l[i - b:i].min() or s < 0 and c[i] > h[i - b:i].max():
            s = 0
        if c[i] > h[i - a:i].max():
            s = 1
        elif c[i] < l[i - a:i].min():
            s = -1
        out[i] = s
    return out


@njit(cache=True)
def _super(h, l, c, a, m):
    out, s, up, dn = np.zeros(len(c), np.int8), 0, np.nan, np.nan
    for i in range(1, len(c)):
        if not np.isfinite(a[i]):
            continue
        mid = (h[i] + l[i]) / 2
        u, d = mid + m * a[i], mid - m * a[i]
        up = u if np.isnan(up) or u < up or c[i - 1] > up else up
        dn = d if np.isnan(dn) or d > dn or c[i - 1] < dn else dn
        if s <= 0 and c[i] > up:
            s = 1
        elif s >= 0 and c[i] < dn:
            s = -1
        out[i] = s
    return out


@njit(cache=True)
def _hold(buy, sell, end_buy, end_sell):
    """Take a side when its trigger fires and keep it until its exit."""
    out, s = np.zeros(len(buy), np.int8), 0
    for i in range(len(buy)):
        if s > 0 and end_buy[i] or s < 0 and end_sell[i]:
            s = 0
        if buy[i]:
            s = 1
        elif sell[i]:
            s = -1
        out[i] = s
    return out


def _mid(h, l, n):
    out = np.full(len(h), np.nan)
    if len(h) >= n:
        w = np.lib.stride_tricks.sliding_window_view
        out[n - 1:] = (w(h, n).max(1) + w(l, n).min(1)) / 2
    return out


def _back(x, n):
    return np.r_[np.full(min(n, len(x)), np.nan), x[:-n]] if n else x


def daily_votes(d1, mn):
    """One vote per closed day. NA until the rule has enough history."""
    h, l, c = d1["h"], d1["l"], d1["c"]
    n, V = len(c), {}
    sg = lambda x: np.where(np.isfinite(x), np.sign(np.nan_to_num(x)), NA).astype(np.int8)
    old = lambda x, k: np.where(np.arange(n) >= k, x, NA).astype(np.int8)
    V["mom12"] = sg(c - _back(c, 252))
    V["mom_mix"] = old(np.sign(sum(np.sign(np.nan_to_num(c - _back(c, k))) for k in (21, 63, 252))), 252)
    s200 = ta.sma(c, 200)
    V["golden"] = sg(ta.sma(c, 50) - s200)
    f = mn["c"] - ta.sma(mn["c"], 10)
    f = ta.asof(mn["tc"], np.where(np.isfinite(f), (f > 0) * 1.0, np.nan), d1["tc"])
    V["faber"] = np.where(np.isfinite(f), np.nan_to_num(f), NA).astype(np.int8)
    V["turtle20"], V["turtle55"] = old(_turtle(h, l, c, 20, 10), 20), old(_turtle(h, l, c, 55, 20), 55)
    mac = ta.ema(c, 12) - ta.ema(c, 26)
    V["macd"] = old(np.nan_to_num(np.sign(mac - ta.ema(mac, 9))), 40)
    V["super"] = old(_super(h, l, c, ta.atr(h, l, c, 10), 3.0), 20)
    ten, kij = _mid(h, l, 9), _mid(h, l, 26)
    a, b = _back((ten + kij) / 2, 26), _back(_mid(h, l, 52), 26)
    V["ichi"] = old(np.where((c > np.fmax(a, b)) & (ten > kij), 1, np.where((c < np.fmin(a, b)) & (ten < kij), -1, 0)), 78)
    ax, way = ta.adx(h, l, c, 14)
    V["adx"] = old(np.where(ax > 25, way, 0), 40)
    r, s5 = ta.rsi(c, 2), ta.sma(c, 5)
    V["rsi2"] = old(_hold((c > s200) & (r < 10), (c < s200) & (r > 90), c > s5, c < s5), 200)
    m = ta.sma(c, 20)
    sd = np.sqrt(np.maximum(0, ta.sma(c * c, 20) - m * m))
    V["boll"] = old(_hold(c < m - 2 * sd, c > m + 2 * sd, c >= m, c <= m), 20)
    k = ta.sma(np.nan_to_num(ta.stoch(h, l, c, 14), nan=50.0), 3)
    p = _back(k, 1)
    V["stoch"] = old(_hold((p < 20) & (k >= 20), (p > 80) & (k <= 80), k > 50, k < 50), 20)
    return V


def votes(symbol, f, d1, mn):
    """(names, votes) with one row for each closed 30-minute candle in `f` (from pipeline.features)."""
    end = f["tc"][-1] if f["n"] else 0
    d1, mn = ({k: x[k][:np.searchsorted(x["tc"], end, side="right")] for k in ("tc", "h", "l", "c")} for x in (d1, mn))
    D, names = daily_votes(d1, mn), members(symbol)
    out = np.full((f["n"], len(names)), NA, np.int8)
    for j, k in enumerate(names):
        if k in D:
            x = ta.asof(d1["tc"], D[k].astype(float), f["tc"])
            out[:, j] = np.where(np.isfinite(x), np.nan_to_num(x), NA)
        else:
            out[:, j] = f["votes"][k]
    return names, out


def count(v):
    """Tally and majority (+1 buy, -1 sell, 0 none) for each row."""
    buy, sell, asked = (v == 1).sum(1), (v == -1).sum(1), (v != NA).sum(1)
    say = buy + sell
    ok = (say >= VIEWS * asked) & (say > 0)
    top = np.maximum(buy, sell) >= SHARE * say - 1e-9
    return dict(buy=buy, sell=sell, asked=asked, way=np.where(ok & top, np.sign(buy - sell), 0).astype(np.int8))


@njit(cache=True)
def _starts(tc, way, ok, quiet):
    out = np.zeros(len(tc), np.bool_)
    last = np.array([-10**12, 0, -10**12])
    for i in range(len(tc)):
        w = way[i]
        if w == 0 or not ok[i]:
            continue
        out[i] = tc[i] - last[w + 1] > quiet
        last[w + 1] = tc[i]
        last[1 - w] = -10**12             # a turn to the other side makes the next turn back news again
    return out


def starts(tc, way):
    """Candles where a new majority appears, in hours when a trade could be entered."""
    return _starts(tc, way, S.can_enter(tc), QUIET)
