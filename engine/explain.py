"""Turns the engine's own numbers into plain words and drawings. Templates only, no AI."""
import numpy as np
from . import sessions as S
from .config import CONTRACT
from .pipeline import GROUPS, GROUP_NAMES, GRADES, METHODS, REGIMES, NA

W = {1: "up", -1: "down", 0: "mixed"}


def _p(f, x):
    return f"{x:,.{CONTRACT[f['symbol']]['digits']}f}"


def method_text(f, m, i):
    v = int(f["votes"][m][i])
    if v == NA:
        return {"r_yield": "US yield data is old or that market is shut", "r_tech": "US shares are closed right now",
                "r_usd": "No fresh US dollar prices", "v_vwap": "No tick volume for this period", "v_rvol": "No tick volume for this period",
                "v_prof": "No volume profile for yesterday", "t_orb": "The opening range is not set yet",
                "m_noise": "Only measured while New York is open"}.get(m, "No data")
    c = f["c"][i]
    up = v > 0
    side = "above" if up else "below"
    if v == 0:
        return {"t_ema": "Averages and price disagree", "t_adx": f"Weak trend (strength {f['adx'][i]:.0f})", "t_htf": "1-hour and 4-hour disagree",
                "t_line": "No clean trend line", "t_orb": "Price is inside the opening range", "m_rsi": f"RSI is neutral ({f['rsi'][i]:.0f})",
                "m_macd": "Momentum is not building", "m_stoch": "No turn from an extreme", "m_div": "No divergence",
                "m_noise": "Price is within its normal range for this time", "s_bos": "No recent structure break", "s_ob": "Price is not reacting to an order block",
                "s_fvg": "Price is not reacting to a gap", "l_day": "Yesterday's high and low were not swept", "l_sess": "Last session's high and low were not swept",
                "l_eq": "No equal highs or lows swept", "v_rvol": "Tick volume is normal", "v_prof": "Inside yesterday's main trading area",
                "r_tech": "Apple and Nvidia disagree"}.get(m, "Neutral")
    last = f["sess_from"][i]
    return {
        "t_ema": f"Price is {side} its 20 and 50 averages, and they point {W[v]}",
        "t_adx": f"Strong {W[v]}trend (strength {f['adx'][i]:.0f})",
        "t_htf": f"1-hour and 4-hour both point {W[v]}",
        "t_line": f"Price is holding {side} a {'rising' if up else 'falling'} trend line",
        "t_orb": f"Price broke {side} the session's opening range",
        "m_rsi": f"RSI is {f['rsi'][i]:.0f}, {'buyers' if up else 'sellers'} in control",
        "m_macd": f"Momentum is building {W[v]}",
        "m_stoch": f"Turned {W[v]} from {'oversold' if up else 'overbought'}",
        "m_div": f"Price made a new {'low' if up else 'high'} but momentum did not",
        "m_noise": f"Price moved {side} its normal range for this time of day",
        "s_bos": f"Structure broke {W[v]}" + (" (change of character)" if f["structure"]["kind"][i] == 2 else ""),
        "s_ob": f"Price bounced {W[v]} from an order block",
        "s_fvg": f"Price filled a gap and turned {W[v]}",
        "l_day": f"Yesterday's {'low' if up else 'high'} was swept, then price closed back {'above' if up else 'below'}",
        "l_sess": f"The {S.NAMES.get(int(last), 'last')} session {'low' if up else 'high'} was swept, then price closed back {'above' if up else 'below'}",
        "l_eq": f"Equal {'lows' if up else 'highs'} were swept, then price closed back {'above' if up else 'below'}",
        "v_vwap": f"Price is {side} VWAP ({_p(f, f['vwap'][i])})",
        "v_rvol": f"Tick volume is {f['rvol'][i]:.1f}x normal on a {'rising' if up else 'falling'} candle" if np.isfinite(f["rvol"][i]) and f["rvol"][i] > 1.5 else f"A burst of tick volume pushed price {W[v]}",
        "v_prof": f"Price is {side} yesterday's main trading area",
        "r_usd": f"The US dollar is {'falling' if up else 'rising'}, which often helps gold {'rise' if up else 'fall'}",
        "r_yield": f"US yields are {'falling' if up else 'rising'}",
        "r_tech": f"Apple and Nvidia are both {'rising' if up else 'falling'}",
    }[m]


SHORT = {"trend": "trend {w}", "momentum": "momentum {w}", "volume": "{s} VWAP"}


def summary(f, dec, preset, i, d):
    """Short line such as: Trend up, liquidity swept, above VWAP."""
    out, v = [], dec["votes"][i]
    ms = lambda g: [m for m in preset.methods[g] if f["votes"][m][i] == d]
    for g in GROUPS:
        if v[GROUPS.index(g)] != d:
            continue
        m = ms(g)
        if g == "trend":
            out.append(f"trend {W[d]}")
        elif g == "momentum":
            out.append(f"momentum {W[d]}")
        elif g == "smart":
            out.append("bounced from an order block" if "s_ob" in m else "gap filled" if "s_fvg" in m else f"structure broke {W[d]}")
        elif g == "liquidity":
            out.append("liquidity swept")
        elif g == "volume":
            out.append(("above" if d > 0 else "below") + " VWAP" if "v_vwap" in m else "strong tick volume" if "v_rvol" in m else "outside yesterday's main area")
        elif g == "related":
            out.append("dollar helping" if "r_usd" in m else "yields helping" if "r_yield" in m else "big tech agrees")
    s = ", ".join(out)
    return s[:1].upper() + s[1:]


def drawings(f, preset, i, d):
    """The actual reasons, as shapes the chart can draw. Every time is a candle open time (UTC)."""
    t, h, l = f["t"], f["h"], f["l"]
    out, V = [], f["votes"]
    has = lambda m: V[m][i] == d
    T = lambda k: int(t[k])
    st = f["structure"]
    if has("s_bos") and st["ref"][i] >= 0:
        r = int(st["ref"][i])
        out.append(dict(kind="break", layer="smart", t1=T(r), t2=T(int(st["last"][i])), price=float(h[r] if d > 0 else l[r]),
                        label="Change of character" if st["kind"][i] == 2 else "Structure break", dir=d))
    z = int(f["ob"][0][i])
    if has("s_ob") and z >= 0:
        out.append(dict(kind="zone", layer="smart", t1=T(z), t2=T(i), top=float(h[z]), bottom=float(l[z]), label="Order block", dir=d))
    z = int(f["fvg"][i])
    if has("s_fvg") and z >= 2:
        a, b = (h[z - 2], l[z]) if d > 0 else (h[z], l[z - 2])
        out.append(dict(kind="zone", layer="smart", t1=T(z - 1), t2=T(i), top=float(max(a, b)), bottom=float(min(a, b)), label="Fair value gap", dir=d))
    for m, nm in (("l_day", "Yesterday's"), ("l_sess", S.NAMES.get(int(f["sess_from"][i]), "Session")), ("l_eq", "Equal")):
        if has(m):
            at, x, y = f["sweep"][m]
            k = int(at[i])
            if k > 0:
                lvl = float((y if d > 0 else x)[k - 1])
                w = ("lows" if d > 0 else "highs") if m == "l_eq" else ("low" if d > 0 else "high")
                out.append(dict(kind="sweep", layer="liquidity", t=T(k), price=lvl, tip=float(l[k] if d > 0 else h[k]), label=f"{nm} {w} swept", dir=d))
    if has("t_line"):
        a, b = (f["swings"][2][i], f["swings"][3][i]) if d > 0 else (f["swings"][0][i], f["swings"][1][i])
        p = l if d > 0 else h
        a, b = int(a), int(b)
        if a > b >= 0:
            y = p[a] + (p[a] - p[b]) / (a - b) * (i - a)
            out.append(dict(kind="line", layer="trend", t1=T(b), p1=float(p[b]), t2=T(i), p2=float(y), label="Trend line", dir=d))
    if has("t_orb"):
        sid, _, start = S.session_ids(t[max(0, i - 400):i + 1])
        out.append(dict(kind="range", layer="trend", t1=int(start[-1]), t2=T(i), top=float(f["or_hi"][i]), bottom=float(f["or_lo"][i]), label="Opening range", dir=d))
    if has("v_prof"):
        out.append(dict(kind="level", layer="volume", price=float(f["va"][0 if d > 0 else 1][i]), label="Yesterday's main area", t1=T(max(0, i - 40)), t2=T(i), dir=d))
    j = max(0, i - 160)
    k = j + int(np.argmax(f["day"][j:i + 1] == f["day"][i]))
    if V["v_vwap"][i] == d:
        out.append(dict(kind="curve", layer="volume", label="VWAP", points=[[T(q), float(f["vwap"][q])] for q in range(k, i + 1) if np.isfinite(f["vwap"][q])], dir=d))
    if V["t_ema"][i] == d:
        out.append(dict(kind="curve", layer="trend", label="50 average", points=[[T(q), float(f["ema50"][q])] for q in range(max(0, i - 90), i + 1) if np.isfinite(f["ema50"][q])], dir=d))
    return out


LEVEL_NAMES = dict(pdh="Yesterday's high", pdl="Yesterday's low", pwh="Last week's high", pwl="Last week's low", sh="{s} high", sl="{s} low")


def levels(f, i, extra_rounds=2):
    """Key levels known at candle i, nearest first."""
    c, out = float(f["c"][i]), []
    s = S.NAMES.get(int(f["sess_from"][i]), "Session")
    for k, nm in LEVEL_NAMES.items():
        x = float(f["levels"][k][i])
        if np.isfinite(x):
            out.append(dict(key=k, price=x, name=nm.format(s=s), rank=3 if k in ("pwh", "pwl") else 2 if k in ("pdh", "pdl") else 1))
    st = CONTRACT[f["symbol"]]["round_step"]
    for q in range(extra_rounds):
        for x in (np.ceil(c / st) * st + q * st, np.floor(c / st) * st - q * st):
            out.append(dict(key="round", price=float(x), name="Round number", rank=0))
    a = float(f["atr"][i]) or 1.0
    for x in out:
        x["dist"] = abs(x["price"] - c)
        x["score"] = x["dist"] / a - 3 * x["rank"]
    out.sort(key=lambda x: x["score"])
    keep = []
    for x in out:                                     # merge levels that sit on top of each other
        if all(abs(x["price"] - y["price"]) > 0.25 * a for y in keep):
            keep.append(x)
    return keep


def wrong_if(f, sig):
    d, p = sig["dir"], _p(f, sig["stop"])
    base = f"Price {'falls to' if d > 0 else 'rises to'} {p}, past the last {'low' if d > 0 else 'high'}. That means {'buyers' if d > 0 else 'sellers'} lost control."
    return base


def build(f, dec, preset, i, sig):
    d = sig["dir"]
    groups = []
    for k, g in enumerate(GROUPS):
        v = int(dec["votes"][i][k])
        groups.append(dict(key=g, name=GROUP_NAMES[g], vote=v, counted=g in preset.counted,
                           methods=[dict(key=m, name=METHODS[m][2], vote=int(f["votes"][m][i]), text=method_text(f, m, i)) for m in preset.methods[g]]))
    cnt = [g for g in groups if g["counted"] and g["vote"] != NA]
    near, major = float(dec["near"][i]), float(dec["major"][i])
    notes = []
    if dec["grade"][i] < dec["raw_grade"][i]:
        notes.append(f"Grade lowered from {GRADES[int(dec['raw_grade'][i])]} because a key level is close ahead.")
    if int(f["regime"][i]) == 2:
        notes.append("The market is unusually volatile, so the stop is wider than normal.")
    return dict(summary=summary(f, dec, preset, i, d), groups=groups, agree=sum(g["vote"] == d for g in cnt), counted=len(cnt),
                say=sum(g["vote"] == d for g in groups), available=sum(g["vote"] != NA for g in groups),
                big={k: int(v[i]) for k, v in f["dirs"].items()}, big_dir=int(f["big"][i]), regime=REGIMES[int(f["regime"][i])],
                session=S.NAMES[int(f["session_close"][i])], wrong_if=wrong_if(f, sig), notes=notes,
                drawings=drawings(f, preset, i, d), levels=levels(f, i)[:8], next_level_r=None if not np.isfinite(near) else round(near, 1))


def loss_review(sig, m1):
    """What went wrong, in plain words, from the minute candles between entry and exit."""
    d, risk = sig["dir"], sig["risk"]
    held = (sig["exit_t"] - sig["t"]) / 60
    who = [GROUP_NAMES[g] for g, v in zip(GROUPS, sig["votes"]) if v == d]
    warned = [GROUP_NAMES[g] for g, v in zip(GROUPS, sig["votes"]) if v == -d]
    parts = []
    way = "up" if d > 0 else "down"
    opp = "down" if d > 0 else "up"
    b = sig.get("best") or 0
    if held <= 15:
        parts.append(f"Price turned {opp} almost straight away and hit the stop in {max(1, round(held))} minutes.")
    elif b >= 0.7:
        parts.append(f"Price went {b:.1f}R {way} first, nearly reaching target 1, then reversed.")
    elif b >= 0.3:
        parts.append(f"Price went {b:.1f}R {way}, stalled, then reversed to the stop.")
    else:
        parts.append(f"Price never really moved {way}. It drifted {opp} to the stop over {held / 60:.1f} hours.")
    k0, k1 = np.searchsorted(m1["t"], [sig["exit_t"], sig["exit_t"] + 7200])
    if k1 - k0 > 30:
        hi, lo = m1["h"][k0:k1].max(), m1["l"][k0:k1].min()
        reach = ((hi - sig["entry"]) if d > 0 else (sig["entry"] - lo)) / risk
        more = ((sig["stop"] - lo) if d > 0 else (hi - sig["stop"])) / risk
        if reach >= 1:
            parts.append("In the next two hours price went back past target 1, so the idea was right but the stop was hit first.")
        elif more >= 1:
            parts.append(f"In the next two hours price kept going {opp}, so the stop did its job.")
        else:
            parts.append("In the next two hours price went sideways.")
    return dict(wrong=who, warned=warned, text=" ".join(parts))
