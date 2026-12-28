"""Turns the saved results into one self-contained page: reports/backtest_report.html"""
import datetime as dt, html, json
import numpy as np
from .. import news, pipeline as P
from ..config import CANDLES, CONTRACT, MARKETS, REPORTS
from . import rules

CSS = """
:root{--bg:#fff;--soft:#f5f6f8;--line:#e2e5ec;--text:#171b26;--t2:#596072;--up:#067a67;--down:#cc1f31;--accent:#1f62e0;--warn:#8f6206}
@media(prefers-color-scheme:dark){:root{--bg:#131722;--soft:#1b202c;--line:#2a303e;--text:#d6d9e1;--t2:#979dab;--up:#22b39a;--down:#f7626e;--accent:#4a8cff;--warn:#d9a441}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.6 Inter,system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:920px;margin:0 auto;padding:48px 20px 96px}h1{font-size:28px;line-height:1.2;margin:0 0 6px;letter-spacing:-.015em}h2{font-size:20px;margin:56px 0 6px;letter-spacing:-.01em}h3{font-size:15px;margin:32px 0 6px}
p{margin:0 0 12px;max-width:70ch}.m{color:var(--t2)}.up{color:var(--up)}.down{color:var(--down)}.warn{color:var(--warn)}.v{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:32px;margin:28px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:24px 0}
.v b{display:block;font-size:26px;line-height:1.2;margin:2px 0 8px}table{border-collapse:collapse;width:100%;margin:6px 0 16px;font-size:14px}th{font-weight:500;color:var(--t2);text-align:right;padding:6px 0 6px 14px;border-bottom:1px solid var(--line);vertical-align:bottom}
td{text-align:right;padding:6px 0 6px 14px;border-bottom:1px solid var(--line)}th:first-child,td:first-child{text-align:left;padding-left:0}.few{color:var(--t2)}.w{overflow-x:auto}
svg{display:block;width:100%;height:auto;margin:8px 0}svg text{font:11px Inter,system-ui,sans-serif;fill:var(--t2)}nav{margin:16px 0 0}nav a{margin-right:18px}a{color:var(--accent)}details{margin:8px 0}summary{cursor:pointer}
#tip{position:fixed;pointer-events:none;background:var(--soft);border:1px solid var(--line);border-radius:4px;padding:4px 8px;font-size:12px;opacity:0}
"""
JS = """
const tip=document.getElementById('tip');document.querySelectorAll('svg[data-p]').forEach(s=>{const p=JSON.parse(s.dataset.p),d=s.querySelector('.dot');
s.addEventListener('pointermove',e=>{const r=s.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*880;let i=Math.round(x/820*(p.length-1));i=Math.max(0,Math.min(p.length-1,i));
d.setAttribute('cx',p[i][0]);d.setAttribute('cy',p[i][1]);d.style.opacity=1;tip.style.opacity=1;tip.textContent=p[i][2];tip.style.left=Math.min(e.clientX+12,innerWidth-190)+'px';tip.style.top=(e.clientY-34)+'px'});
s.addEventListener('pointerleave',()=>{tip.style.opacity=0;d.style.opacity=0})})
"""
day = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%d %b %Y").lstrip("0")


def R(x, d=2):
    if x is None:
        return "–"
    c = "up" if x > 0 else "down" if x < 0 else ""
    return f'<span class="{c}">{"+" if x > 0 else "−" if x < 0 else ""}{abs(x):.{d}f}R</span>'


def pc(x):
    return "–" if x is None else f"{x * 100:.0f}%"


def table(head, rows):
    return '<div class="w"><table><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table></div>"


SUM = ["", "Trades", "Won", "Average win", "Average loss", "Average", "Profit factor", "Worst drop", "Losing streak"]


def srow(name, s):
    if not s or not s.get("n"):
        return [name, 0] + ["–"] * 7
    few = ' <span class="few">(too few to trust)</span>' if s["n"] < 30 else ""
    return [name + few, s["n"], pc(s["win_rate"]), R(s["avg_win"]), R(s["avg_loss"]), R(s["avg"], 3), f'{s["pf"]:.2f}' if s["pf"] is not None else "–", f'{s["max_dd"]:.1f}R', s["streak"]]


def line(t, r, label):
    """Running total in R with a hover readout."""
    if len(r) < 3:
        return ""
    e = np.cumsum(r)
    k = np.unique(np.linspace(0, len(e) - 1, min(len(e), 700)).astype(int))
    lo, hi = min(0, e.min()), max(0, e.max())
    X, Y = lambda i: i / (len(k) - 1) * 820, lambda v: 14 + 190 * (1 - (v - lo) / ((hi - lo) or 1))
    pts = [[round(X(j), 1), round(Y(e[i]), 1), f"{day(t[i])}: {e[i]:+.1f}R after {i + 1} trades"] for j, i in enumerate(k)]
    d = "M" + "L".join(f"{a},{b}" for a, b, _ in pts)
    yrs = [(j, day(t[i])[-4:]) for j, i in enumerate(k) if j and day(t[i])[-4:] != day(t[k[j - 1]])[-4:]]
    ax = "".join(f'<text x="{X(j):.0f}" y="222" text-anchor="middle">{y}</text>' for j, y in yrs)
    end = f'<text x="828" y="{Y(e[-1]) + 4:.0f}">{e[-1]:+.0f}R</text>' if abs(Y(e[-1]) - Y(0)) > 13 else ""
    return (f'<svg viewBox="0 0 880 228" role="img" aria-label="{html.escape(label)}: {e[-1]:+.1f}R after {len(r)} trades" data-p="{html.escape(json.dumps(pts))}">'
            f'<line x1="0" x2="820" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="var(--line)" stroke-width="1"/><text x="828" y="{Y(0) + 4:.0f}">0R</text>{end}'
            f'<path d="{d}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/><circle class="dot" r="4" fill="var(--accent)" stroke="var(--bg)" stroke-width="2" style="opacity:0"/>{ax}</svg>')


def grades_line(g):
    a, b, c = (g.get(k, {}) for k in ("A+", "A", "B"))
    got = [(k, x["avg"], x["n"]) for k, x in (("A+", a), ("A", b), ("B", c)) if x.get("n", 0) >= 20]
    if len(got) < 2:
        return "Too few trades per grade to say whether better grades do better."
    ok = all(got[i][1] >= got[i + 1][1] for i in range(len(got) - 1))
    return "Better grades did better." if ok else "Better grades did <strong>not</strong> do better here. Treat the grade as a measure of agreement, not of quality."


def grade_study(source):
    """All markets and timeframes together, tuning data only: do better grades do better?"""
    q = REPORTS / f"tuning_{source}.json"
    if not q.exists():
        return ""
    g = {k: [] for k in (3, 2, 1)}
    for us in json.loads(q.read_text()).values():
        for u in us:
            for r, k in zip(u["oos_r"], u["oos_grade"]):
                g[k].append(r)
    avg = {k: sum(v) / len(v) if v else None for k, v in g.items()}
    sd = lambda v: (sum((x - sum(v) / len(v)) ** 2 for x in v) / len(v) / len(v)) ** 0.5 if v else 0
    clear = avg[3] is not None and avg[1] is not None and avg[3] - avg[1] > 2 * (sd(g[3]) ** 2 + sd(g[1]) ** 2) ** 0.5
    say = "Better grades did better." if clear else "The difference is no bigger than chance. <strong>A higher grade means more groups agree. It does not mean a better trade.</strong> No re-grading was found on tuning data that could be justified, so the rules were left as they were."
    return "<h3>Do better grades do better?</h3><p>" + say + "</p>" + table(["Grade", "Trades", "Average"], [[n, f"{len(g[k]):,}", R(avg[k], 3)] for k, n in ((3, "A+"), (2, "A"), (1, "B"))]) + '<p class="m">Years the settings had not seen, all four timeframes and both markets together.</p>'


WHY = dict(trades="too few trades", profit="it lost money after costs", luck="the result could easily be luck", random="random entries did about as well", few="it relied on a few big winners",
           costs="it fails when costs are a bit worse", tries="after counting every version tried, the edge is not convincing")


def verdict_block(s, r):
    m, c = r["main"], {"Passed": "up", "Weak": "warn", "Failed": "down"}[r["verdict"]]
    bad = [WHY[k] for k, ok in r["checks"].items() if not ok]
    say = "It passed every check." if not bad else "Why: " + "; ".join(bad) + "."
    return f'<div><span class="m">{CONTRACT[s]["name"]} ({s})</span><b class="{c}">{r["verdict"]}</b><p>{say}</p><p class="m">{m.get("n", 0)} trades on the locked data, average {R(m.get("avg"), 3)}, {pc(m.get("win_rate"))} winners.</p></div>'


def market(s, r):
    m, nm, pr, cost = r["main"], CONTRACT[s]["name"], r["preset"], r["cost"]
    tr = sorted([x for x in r["trades"] if x["status"] not in ("open", "expired")], key=lambda x: x["t"])
    G = P.GROUP_NAMES
    o = [f'<h2 id="{s}">{nm}: {r["verdict"]}</h2><p class="m">Locked test: {day(r["lock"])} to {day(r["end"])}. Frozen version {r["version"]}, {pr["tf"]} candles, '
         f'{"half closed at 1R and the rest at " + format(pr["t2"], "g") + "R" if pr["plan"] == "two" else "one exit at 2R"}, smallest stop {pr["stop_floor"]}x the normal candle range.</p>',
         "<h3>The seven checks</h3>", table(["Check", "Needed", "Result"], [[a, b, '<span class="up">Yes</span>' if r["checks"][k] else '<span class="down">No</span>'] for k, a, b in rules.TEXT]),
         "<h3>Locked test, after costs</h3>", line([x["t"] for x in tr], [x["r"] for x in tr], f"{nm} running total on locked data"),
         table(SUM, [srow("All trades", m)])]
    b, rn = r["boot"], r["random"]
    o += [table(["Compared with", "Average"], [["This strategy", R(m.get("avg"), 3)], ["90% range from resampling weeks", f"{R(b[0], 3)} to {R(b[1], 3)}"], ["Random entries, same stops, targets, sessions and direction mix", R(rn["avg"], 3)],
          ["Random entries, luckiest 5 in 100", R(rn["p95"], 3)], ["This strategy without its best 2% of trades", R(r["trimmed"], 3)], ["Worse costs: 1.5x spread, 2x slippage", R(r["worse"].get("avg"), 3)],
          ["A cheaper broker (comparison only, not used in the verdict)", R(r["cheap"].get("avg"), 3)], ["No costs at all (impossible, shows what costs take)", R(r["free"].get("avg"), 3)]]),
          f'<p class="m">Beat {rn["beat"] * 100:.0f} of 100 random runs. {r["variations"]} variations were tried on tuning data. After adjusting for that, the chance the walk-forward edge is real is {"under 1" if r["dsr"] < 0.01 else format(r["dsr"] * 100, ".0f")}% (needs 95%).</p>']
    k = r["risk"]
    if k:
        o += ["<h3>How bad could it get?</h3>", table(["Same trades in 5,000 random orders", "Typical", "Bad case (1 in 20)"], [["Biggest drop from a peak", f'{k["dd_typical"]}R', f'{k["dd_bad"]}R'], ["Longest losing streak", k["streak_typical"], k["streak_bad"]]])]
    for title, key, extra in (("By grade", "by_grade", grades_line(r["by_grade"])), ("By session", "by_session", ""), ("By year", "by_year", ""), ("By direction", "by_direction", ""), ("By market type", "by_regime", ""), ("Exit plans on the same signals", "plans", "The plan was chosen on tuning data. The others are shown for information.")):
        rows = r[key]
        ks = [g for g in ("A+", "A", "B") if g in rows] if key == "by_grade" else rows
        o += [f"<h3>{title}</h3>", f"<p>{extra}</p>" if extra else "", table(SUM, [srow(g, rows[g]) for g in ks])]
    o += ["<h3>By group on the locked data</h3><p class=m>Average result when the group agreed with the trade, and when it did not.</p>",
          table(["Group", "Role", "Agreed", "Trades", "Did not", "Trades"], [[G[g], "Counts" if x["counted"] else "Watching only", R(x["agreed"].get("avg"), 3), x["agreed"]["n"], R(x["did_not"].get("avg"), 3), x["did_not"]["n"]] for g, x in r["by_group"].items()])]
    f = r["fit"]
    if f:
        o += ["<h3>Would it fit a $100 account at 1% risk?</h3>", f'<p>{f["could_take"]} of {f["signals"]} trades fit. The smallest lot typically risks ${f["typical_risk"]:.2f}, against the $1.00 that 1% allows.</p>',
              table(["Account needed to take", "Balance"], [["half of the signals", f'${f["need50"]:,.0f}'], ["80% of the signals", f'${f["need80"]:,.0f}'], ["95% of the signals", f'${f["need95"]:,.0f}']]), "" if f["verified"] else f'<p class="warn">{f["note"]}</p>']
    # tuning section
    o += [f"<h2>{nm}: how the settings were chosen</h2><p>Older 80% only. Settings were picked on past years, then scored on the next year they had never seen. The best timeframe by that score was frozen before the locked data was opened.</p>",
          table(["Entry candle"] + SUM[1:] + ["Random"], [srow(u["tf"] + (" (chosen)" if u["tf"] == pr["tf"] else ""), u["oos"]) + [R(u["random_avg"], 3)] for u in r["tuned"]]),
          line(r["oos"]["t"], r["oos"]["r"], f"{nm} walk-forward running total")]
    u = next(x for x in r["tuned"] if x["tf"] == pr["tf"])
    o += ["<h3>Each group alone, and the result without it</h3>", table(["Group", "Role", "Alone", "Trades", "Full mix without it", "Trades"],
          [[G[g], "Counts" if g in pr["counted"] else "Watching only", R(u["alone"][g].get("avg"), 3), u["alone"][g]["n"], R(u["without"][g].get("avg"), 3), u["without"][g]["n"]] for g in P.GROUPS]),
          f'<p class="m">Full mix, same period: {R(u["oos"].get("avg"), 3)}. {"Counted only because a grade needs three groups, not because they helped: " + ", ".join(G[g] for g in u["forced"]) + "." if u["forced"] else ""}</p>',
          f'<p>Trading <em>against</em> the big direction was tested too: {R(u["against"].get("avg"), 3)} over {u["against"]["n"]} trades.</p>',
          "<h3>Each method alone</h3>", table(["Method", "Group"] + SUM[1:3] + ["Average", "Profit factor"], [[P.METHODS[x["method"]][2] + (" (in use)" if x["method"] in pr["methods"][x["group"]] else ""), G[x["group"]], x["n"], pc(x.get("win_rate")), R(x.get("avg"), 3), f'{x["pf"]:.2f}' if x.get("pf") else "–"] for x in sorted(u["methods"], key=lambda x: -(x.get("avg") or -9))]),
          f'<p class="m">Costs used: spread {cost["spread"]:.2f} when a minute has no measured spread, slippage {cost["slip"]} per side, commission {cost["commission"]:.2f} per unit.</p>']
    return "".join(o)


def write(source="histdata"):
    res = {s: json.loads((REPORTS / f"result_{s}_{source}.json").read_text()) for s in MARKETS if (REPORTS / f"result_{s}_{source}.json").exists()}
    q = {s: json.loads((CANDLES / f"{s}_quality.json").read_text()) for s in MARKETS if (CANDLES / f"{s}_quality.json").exists()}
    led = REPORTS / "locked_test_ledger.json"
    led = json.loads(led.read_text()) if led.exists() else []
    label = "Pepperstone prices from MT5." + (" The strategy was chosen on another company's prices (HistData.com) and then left unchanged. The walk-forward, group and method figures below come from those older prices." if any(r.get("tuned_on", source) != source for r in res.values()) else "") if source == "mt5" else "Not Pepperstone prices (HistData.com). Treat results as a guide until MT5 prices replace them."
    allpass = all(r["verdict"] == "Passed" for r in res.values())
    body = [f'<h1>Does it work?</h1><p class="m">Automatic backtest, {dt.date.today():%d %B %Y}. {label}</p><div class="v">{"".join(verdict_block(s, r) for s, r in res.items())}</div>',
            "<p>Both markets passed on data the tuning never saw. Past results still do not promise future ones.</p>" if allpass else '<p><strong>Do not trade this with real money.</strong> A market that did not pass is marked "Unproven" everywhere in the app. Use its signals to practise and learn.</p>',
            '<p class="m">R is the amount risked on one trade. +2R means winning twice the risk; −1R means losing the full stop.</p>',
            "<nav>" + "".join(f'<a href="#{s}">{CONTRACT[s]["name"]}</a>' for s in res) + '<a href="#method">How it was tested</a></nav>']
    body += [market(s, r) for s, r in res.items()]
    body += ['<h2 id="method">How it was tested</h2><p>Signals use closed candles only. Entry is one minute after the candle closes, at the price you would really get. Spread and slippage are charged on every trade. If a one-minute candle touches both the stop and the target, it counts as a loss. Trades close before the New York day ends, so nothing is held overnight. No signals 30 minutes either side of high-impact US news.</p>',
             grade_study(source),
             "<h3>One rule was changed during tuning</h3><p>The first Nasdaq run chose groups that almost never agree, which left 3 to 6 trades on two timeframes. The rule now adds the next-ranked group when a choice gives fewer than 60 training trades. It looks at the number of trades, not at profit. It was changed before Nasdaq's locked data was opened, gold's choice is identical under both versions, and the variations from the first run still count in the luck adjustment.</p>",
             "<h3>Data</h3>", table(["Market", "Minutes", "From", "To", "Duplicates removed", "Bad candles removed", "Price spikes removed"],
             [[CONTRACT[s]["name"], f'{x.get("rows", 0):,}', x.get("from", "–"), x.get("to", "–"), x.get("duplicates", "–"), x.get("bad", "–"), x.get("spikes", "–")] for s, x in q.items()]),
             f'<p class="m">2023 has about 12% fewer minutes than other years in this source. Tick volume counts price changes, not real traded volume. {html.escape(news.COVERAGE)}</p>',
             "<h3>Each time the locked data was opened</h3>", table(["When", "Market", "Version", "Reason", "Times opened"], [[x["at"], CONTRACT[x["symbol"]]["name"], x["version"], html.escape(x["reason"]), x["times_opened"]] for x in led if x["source"] == source])]
    (REPORTS / "backtest_report.html").write_text(f'<!doctype html><html lang="en"><meta charset="utf8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Plumbline backtest</title><style>{CSS}</style><main>{"".join(body)}</main><div id="tip"></div><script>{JS}</script></html>', encoding="utf8")
    return REPORTS / "backtest_report.html"
