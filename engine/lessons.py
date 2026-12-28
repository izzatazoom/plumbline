"""What setups teach us. Compares setups that had something with setups that did not.

Rules fixed on 28 December 2026, before any live setup finished:
- nothing:  the difference is small, or flips between the older and the newer past.
- watching: same direction in both halves of the past, at least 50 setups each side, and a gap that chance rarely makes (t of 2).
- idea:     watching, and at least 30 live setups each side point the same way. Only then is it brought to the owner.
It reads results. It never changes a signal, a grade or the strategy.
"""
import numpy as np
from . import pipeline as P, sessions as S
from .explain import GROUP_NAMES

PAST_EACH, LIVE_EACH, GAP_T = 50, 30, 2.0
DONE = lambda x: x["status"] not in ("open", "expired")


def traits(x):
    """Everything known when the signal was given. Nothing from after it."""
    out = {f"Grade {g}": x["grade"] == g for g in ("A+", "A", "B")}
    out |= {f"{S.NAMES[k]} session": x["session"] == k for k in (S.ASIA, S.LONDON, S.NEWYORK)}
    out |= {f"{n} market": x["regime"] == k for k, n in P.REGIMES.items()}
    out["Buy"] = x["dir"] > 0
    for g, v in zip(P.GROUPS, x["votes"]):
        if v != 9:                                  # 9 means the group had no data
            out[f"{GROUP_NAMES[g]} agreed"] = v == x["dir"]
    if x.get("panel") is not None:                  # the strategy vote at that moment
        out["Strategy vote agreed"] = x["panel"] == x["dir"]
    return out


def split(rows, name):
    a, b = [], []
    for x in rows:
        t = traits(x)
        if name in t:
            (a if t[name] else b).append(x["r"])
    return np.array(a, float), np.array(b, float)


def gap(a, b):
    if len(a) < 5 or len(b) < 5:
        return None, 0.0
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    d = float(a.mean() - b.mean())
    return d, float(d / se) if se > 0 else 0.0


def judge(past, live, name):
    a, b = split(past, name)
    d, t = gap(a, b)
    old, new = gap(*split([x for x in past if not x["unseen"]], name))[0], gap(*split([x for x in past if x["unseen"]], name))[0]
    la, lb = split(live, name)
    ld = gap(la, lb)[0]
    state = "nothing"
    if d is not None and old is not None and new is not None and min(len(a), len(b)) >= PAST_EACH and abs(t) >= GAP_T and old * d > 0 and new * d > 0:
        state = "watching"
        if min(len(la), len(lb)) >= LIVE_EACH and ld * d > 0:
            state = "idea"
    f = lambda v: round(float(v.mean()), 3) if len(v) else None
    return dict(name=name, state=state, n=len(a), avg=f(a), other_n=len(b), other_avg=f(b), older=old, newer=new, t=round(t, 2),
                live_n=len(la), live_avg=f(la), live_other_n=len(lb), live_other_avg=f(lb))


def study(past, live):
    past, live = [x for x in past if DONE(x)], [x for x in live if DONE(x)]
    names = list(dict.fromkeys(n for x in past + live for n in traits(x)))
    rows = [judge(past, live, n) for n in names]
    order = {"idea": 0, "watching": 1, "nothing": 2}
    return sorted((r for r in rows if r["n"] or r["live_n"]), key=lambda r: (order[r["state"]], -abs(r["t"])))


def review(x, m1, loss_review):
    """One finished setup in plain words."""
    if x["status"] == "expired":
        return "Price ran away before you could enter, so there was no trade."
    if x["r"] < -0.05:
        return loss_review(x, m1)["text"]
    best = x.get("best") or 0
    if x["r"] > 0.05:
        return f"It made {x['r']:.1f}R. At its best it was {best:.1f}R ahead." + (" It closed at the end of the day, before reaching the target." if x["status"] == "closed" else "")
    return f"It ended about level. At its best it was {best:.1f}R ahead."
