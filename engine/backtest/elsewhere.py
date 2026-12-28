"""Does the frozen strategy hold up on markets it has never seen? Run: python -m engine.backtest.elsewhere [--fetch]

Fixed on 28 December 2026 before any of these prices were read: same presets, nothing tuned, all history MT5 has, all costs.
It counts as support only if all the new markets of a group together average above zero with the low end of the weekly range above zero.
Prices are multiplied by a constant so that round-number levels and slippage have the same relative size as on the home market.
"""
import json, sys, time
import numpy as np
from .. import news, pipeline as P
from ..config import CONTRACT, GOLD, NAS, REPORTS
from ..data import related, store
from . import stats
from .run import PRESETS, STUDY_START, WARM, base_cost

GROUPS = {NAS: {"US500": r"^(US500|SPX500|SP500)", "US30": r"^(US30|DJ30|WS30)", "GER40": r"^(GER40|DE40|DAX40)", "UK100": r"^(UK100|FTSE100)", "JPN225": r"^(JPN225|JP225|JPN225X)"},
          GOLD: {"XAGUSD": r"^XAGUSD", "XPTUSD": r"^XPTUSD"}}


def fetch():
    """Only while the market is closed: a long MT5 download makes the live app wait."""
    import re
    from server.live import market_open
    from ..data.mt5 import Mt5Source
    s = Mt5Source().connect()
    names = [x.name for x in s.mt5.symbols_get()]
    for g in GROUPS.values():
        for k, pat in g.items():
            if store.path(k, "mt5").exists():
                continue
            if market_open():
                print("The market is open. Run this at the weekend."); return
            hit = sorted((n for n in names if re.match(pat, n, re.I)), key=len)
            if not hit:
                print(k, "not offered by this broker", flush=True); continue
            s.symbols[k] = hit[0]
            s.mt5.symbol_select(hit[0], True); time.sleep(1)
            f = s.m1(k, int(time.time()) - int(12 * 365.25 * 86400), int(time.time()))
            if f is None:
                print(k, hit[0], "no history", flush=True); continue
            store.save_m1(k, "mt5", f)
            print(k, hit[0], len(f["t"]), np.datetime64(int(f["t"][0]), "s"), "typical spread", np.nanmedian(f["sp"]), flush=True)


def one(home, k):
    m = store.load_m1(k, "mt5")
    x = CONTRACT[home]
    z = float(store.load_m1(home, "mt5", start=int(m["t"][-1]) - 7 * 86400)["c"][-1] / m["c"][-1])
    m = {q: (v * z if q in ("o", "h", "l", "c", "sp") else v) for q, v in m.items()}
    since = max(STUDY_START, int(m["t"][0]) + WARM)
    p = P.Preset(**json.loads((PRESETS / f"{home}.json").read_text()))
    _, _, sig = P.run(home, m, related.load(home, "mt5"), news.times(), p, base_cost(home, m, "mt5"), since=since)
    done = [(s["t"], s["r"]) for s in sig if s["status"] not in ("open", "expired")]
    t, r = np.array([a for a, _ in done], np.int64), np.array([b for _, b in done], float)
    return dict(market=k, home=home, since=since, version=p.version(), **stats.summary(r), range=stats.boot_weeks(r, t)), t, r


def message(x):
    """The result in plain words, for the owner."""
    L = ["TEST ON MARKETS IT HAD NEVER SEEN"]
    for h, g in x["groups"].items():
        a = g["together"]
        L.append(f"{CONTRACT[h]['name']} strategy: {a['avg']:+.2f}R on average over {a['n']} trades on {', '.join(m['market'] for m in g['markets'])}. "
                 + ("It held up. That is real support, not proof." if g["support"] else "It did not hold up, so its past profit may be luck." if h == NAS else "It did not hold up."))
    return "\n".join(L + ["Nothing was changed. Keep to the demo account."])


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch(); sys.exit()
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(h, k) for h, g in GROUPS.items() for k in g if store.path(k, "mt5").exists()]
    out = {}
    with ProcessPoolExecutor(3) as ex:
        res = list(ex.map(one, *zip(*jobs)))
    for h in GROUPS:
        mine = [x for x in res if x[0]["home"] == h]
        if not mine:
            continue
        t, r = np.concatenate([x[1] for x in mine]), np.concatenate([x[2] for x in mine])
        o = np.argsort(t, kind="stable")
        all_ = {**stats.summary(r[o]), "range": stats.boot_weeks(r[o], t[o])}
        out[h] = dict(markets=[x[0] for x in mine], together=all_, support=bool(all_["range"][0] is not None and all_["range"][0] > 0))
        for x in [a[0] for a in mine] + [dict(market="TOGETHER", **all_)]:
            print(h, {q: x.get(q) for q in ("market", "n", "win_rate", "avg", "t", "range")})
    (REPORTS / "elsewhere.json").write_text(json.dumps(dict(at=time.strftime("%Y-%m-%d %H:%M"), groups=out), indent=1))
