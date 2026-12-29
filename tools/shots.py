"""Takes screenshots of every screen in Microsoft Edge. Usage: python tools/shots.py OUT_DIR [name ...]"""
import sys, json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = "http://localhost:8792/"      # a throwaway copy, never the real one
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
only = set(sys.argv[2:])
SIZES = dict(laptop=(1440, 860, 1, False), iphone=(390, 844, 2, True), android=(412, 915, 2, True), land=(844, 390, 2, True))
sig = "async(o)=>{const r=await(await fetch(`/api/signals?symbol=${o.s}&kind=backtest&limit=300`)).json();const x=r.find(q=>q.result===o.r&&(!o.g||q.grade===o.g))||r[0];return x.id}"


def go(pg, page):                                   # open a page through the visible controls
    phone = pg.locator(".ptabs").count() > 0
    if phone:
        if page in ("Today", "Chart", "Signals", "Journal", "More"):
            pg.locator(".ptabs button", has_text=page).click()
        else:
            pg.locator(".ptabs button", has_text="More").click(); pg.locator(".menu-list button", has_text=page).first.click()
    elif page == "Game plan": pg.locator(".side .tabs button", has_text=page).click()
    elif page in ("Signals", "Track record", "Journal", "Backtest"): pg.locator(".bottom .tabs button", has_text=page).click()
    elif page == "Replay": pg.locator(".topbar button", has_text="Replay").click()
    elif page != "Chart": pg.locator(f".topbar button[aria-label='{page}']").click()


JOBS = []
def job(name, size, page="Chart", result=None, theme="dark", sym="XAUUSD", tf="M30", grade=None, full=False, extra=None, tour=False):
    JOBS.append(dict(name=name, size=size, page=page, result=result, theme=theme, sym=sym, tf=tf, grade=grade, full=full, extra=extra, tour=tour))


for z in ("laptop", "iphone"):
    job(f"{z}-chart", z); job(f"{z}-win", z, result="win"); job(f"{z}-loss", z, result="loss", sym="NAS100", full=z == "iphone")
    for p in ("Signals", "Track record", "Journal", "Backtest", "Game plan", "Settings", "Alerts", "Demo test"): job(f"{z}-{p.lower().replace(' ', '-')}", z, page=p)
    job(f"{z}-replay-start", z, page="Replay"); job(f"{z}-replay", z, page="Replay", extra="replay"); job(f"{z}-tour", z, tour=True); job(f"{z}-tour4", z, tour=True, extra="tour4")
job("laptop-light", "laptop", result="win", theme="light"); job("iphone-light", "iphone", theme="light", sym="NAS100")
job("laptop-layers", "laptop", extra="layers"); job("laptop-all-layers", "laptop", result="win", extra="all"); job("laptop-h4", "laptop", tf="H4"); job("laptop-d1", "laptop", tf="D1"); job("iphone-more", "iphone", page="More")
job("android-chart", "android", sym="NAS100"); job("android-win", "android", result="win"); job("android-more", "android", page="More")
job("land-chart", "land"); job("land-win", "land", result="win"); job("land-signals", "land", page="Signals"); job("land-replay", "land", page="Replay", extra="replay")


def run(jobs):
    log = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        for j in jobs:
            w, h, dpr, touch = SIZES[j["size"]]
            c = b.new_context(viewport=dict(width=w, height=h), device_scale_factor=dpr, has_touch=touch, is_mobile=touch)
            layers = dict(signals=True, levels=True, sessions=True, averages=True, vwap=True, volume=True, old=True, r_trend=True, r_smart=True, r_liquidity=True, r_volume=True)
            c.add_init_script(f"localStorage.setItem('pl.theme','{j['theme']}');localStorage.setItem('pl.sym','{j['sym']}');localStorage.setItem('pl.tf','{j['tf']}');" + ("" if j["tour"] else "localStorage.setItem('pl.toured','1');") + (f"localStorage.setItem('pl.layers','{json.dumps(layers)}');" if j["extra"] == "all" else ""))
            pg = c.new_page(); errs = []
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None); pg.on("pageerror", lambda e: errs.append(str(e)))
            try:
                pg.goto(URL); pg.wait_for_selector(".ptabs, .desk", timeout=20000)
                if pg.locator(".ptabs").count(): pg.locator(".ptabs button", has_text="Chart").click()       # phones open on Today
                pg.wait_for_selector(".chart canvas", timeout=20000); pg.wait_for_selector(".chart-busy", state="detached", timeout=20000); pg.wait_for_timeout(700)
                if j["result"]:
                    i = pg.evaluate(sig, dict(s=j["sym"], r=j["result"], g=j["grade"])); pg.goto(URL + "?signal=" + i); pg.wait_for_selector(".detail", timeout=20000); pg.wait_for_timeout(1300)
                    if j["full"]: pg.locator(".grab").click(); pg.wait_for_timeout(400)
                elif j["page"] != "Chart": go(pg, j["page"]); pg.wait_for_timeout(900)
                if j["extra"] == "layers": pg.locator("button[aria-label='Layers']").click(); pg.wait_for_timeout(300)
                if j["extra"] == "replay":
                    pg.locator("text=Random day, date hidden").click(); pg.wait_for_selector(".transport", timeout=20000); pg.locator("button[aria-label=Fast]").click()
                    pg.wait_for_selector(".answers", timeout=40000); pg.locator(".answers button").first.click(); pg.wait_for_selector(".replay-side .groups", timeout=9000); pg.wait_for_timeout(500)
                if j["tour"]:
                    pg.wait_for_selector(".tour-card", timeout=20000); pg.wait_for_timeout(700)
                    if j["extra"] == "tour4":
                        for _ in range(3): pg.locator(".tour-card .btn").click(); pg.wait_for_timeout(500)
                over = pg.evaluate("document.documentElement.scrollWidth>innerWidth+1")
                if over: errs.append("PAGE WIDER THAN SCREEN")
            except Exception as e:
                errs.append("FAILED " + str(e).split("\n")[0])
            pg.screenshot(path=str(OUT / (j["name"] + ".png")))
            if errs: log.append((j["name"], errs[:4]))
            c.close()
        b.close()
    return log


if __name__ == "__main__":
    import trycopy
    trycopy.start(8792)
    todo = [j for j in JOBS if not only or j["name"] in only]
    with ThreadPoolExecutor(5) as ex:
        out = [x for r in ex.map(run, [todo[i::5] for i in range(5)]) for x in r]
    print(len(todo), "screens;", len(out), "with errors")
    for x in out: print(x)
