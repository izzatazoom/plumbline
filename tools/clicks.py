"""Uses the app the way a person would and checks what happens. Run while the app is running in practice playback."""
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright

OPEN = {}
URL = "http://localhost:8791/?debug=1"      # a throwaway copy, never the real one


def ctx(p, w, h, touch=False, tf="M30"):
    b = p.chromium.launch(channel="msedge")
    c = b.new_context(viewport=dict(width=w, height=h), has_touch=touch, is_mobile=touch, device_scale_factor=2 if touch else 1, permissions=["clipboard-read", "clipboard-write"])
    c.add_init_script(f"if(!localStorage.getItem('pl.toured')){{localStorage.setItem('pl.toured','1');localStorage.setItem('pl.tf','{tf}')}}")
    pg = c.new_page(); pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(str(e))); pg.on("console", lambda m: pg.errs.append(m.text) if m.type == "error" else None)
    pg.goto(URL); pg.wait_for_selector(".ptabs, .desk")
    if touch: pg.locator(".ptabs button", has_text="Chart").tap()       # phones open on Today
    pg.wait_for_selector(".chart canvas"); pg.wait_for_selector(".chart-busy", state="detached", timeout=30000); pg.wait_for_timeout(700)
    return b, pg


R = "()=>{const k=window.__core,r=k.chart.timeScale().getVisibleLogicalRange();const i=Math.round(r.from);return {n:k.bars.length,t:k.bars[Math.max(0,i)].t,from:r.from}}"


def paging(p, out):
    b, pg = ctx(p, 1440, 860)
    a = pg.evaluate(R)
    pg.evaluate("()=>window.__core.chart.timeScale().setVisibleLogicalRange({from:120,to:250})"); t0 = pg.evaluate("()=>window.__core.bars[120].t")
    pg.wait_for_timeout(2500); z = pg.evaluate(R)
    out("older candles load", z["n"] > a["n"], f'{a["n"]} to {z["n"]}')
    out("chart does not jump while they load", abs(z["t"] - t0) <= 1800, f'{z["t"] - t0} s')
    ts = pg.evaluate("()=>{const t=window.__core.bars.map(b=>b.t);return t.every((x,i)=>!i||x>t[i-1])}"); out("candles in order, none twice", ts)
    pg.locator(".to-end").click(); pg.wait_for_timeout(1700); out("button returns to the newest candle", pg.locator(".to-end").count() == 0)
    # price scale drag, then double-click to reset
    s = "()=>{const k=window.__core;return k.series.priceToCoordinate(k.bars[k.bars.length-1].c+20)-k.series.priceToCoordinate(k.bars[k.bars.length-1].c)}"
    x0 = pg.evaluate(s); box = pg.locator(".chart").bounding_box(); X, Y = box["x"] + box["width"] - 25, box["y"] + 300
    pg.mouse.move(X, Y); pg.mouse.down(); pg.mouse.move(X, Y + 130, steps=8); pg.mouse.up(); pg.wait_for_timeout(200); x1 = pg.evaluate(s)
    pg.mouse.dblclick(X, Y); pg.wait_for_timeout(300); x2 = pg.evaluate(s)
    out("price scale stretches by dragging", abs(x1) < abs(x0) * .9, f"{x0:.0f} to {x1:.0f}"); out("double-click resets it", abs(x2 - x0) < abs(x0) * .12, f"{x2:.0f}")
    out("no errors (paging)", not pg.errs, str(pg.errs[:2])); b.close()


def drawing(p, out):
    b, pg = ctx(p, 1440, 860)
    shapes = "()=>window.__core.overlay.state.shapes.length"
    base = pg.evaluate(shapes)
    def drag(x0, y0, x1, y1): pg.mouse.move(x0, y0); pg.mouse.down(); pg.mouse.move(x1, y1, steps=6); pg.mouse.up(); pg.wait_for_timeout(150)
    pg.keyboard.press("t"); drag(300, 300, 520, 420); out("trend line by dragging", pg.evaluate(shapes) == base + 1)
    pg.keyboard.press("h"); pg.mouse.click(400, 520); pg.wait_for_timeout(150); out("horizontal line by clicking", pg.evaluate(shapes) == base + 2)
    pg.keyboard.press("x"); drag(600, 300, 760, 420); out("box", pg.evaluate(shapes) == base + 3)
    pg.keyboard.press("m"); drag(500, 300, 620, 500); out("measure shows but is not saved", pg.evaluate(shapes) == base + 3 and pg.evaluate("()=>!!window.__core.overlay.state.draft"))
    pg.wait_for_timeout(400); pg.reload(); pg.wait_for_function("()=>window.__core&&window.__core.bars.length>0"); pg.wait_for_timeout(900); out("drawings are saved", pg.evaluate(shapes) == base + 3)
    y = pg.evaluate("()=>{const k=window.__core,s=k.overlay.state.shapes.find(x=>x.kind==='hline');return k.series.priceToCoordinate(s.a.p)}"); bx = pg.locator(".chart").bounding_box()
    pg.mouse.click(bx["x"] + 40, bx["y"] + y); pg.wait_for_timeout(200); pg.keyboard.press("Delete"); pg.wait_for_timeout(200); out("select and delete one", pg.evaluate(shapes) == base + 2)
    pg.on("dialog", lambda d: d.accept()); pg.locator("button[aria-label='Clear drawings']").click(); pg.wait_for_timeout(300); out("clear all", pg.evaluate(shapes) == 0)
    pg.keyboard.press("n"); pg.wait_for_timeout(1200); out("N switches to Nasdaq", pg.locator(".legend-name").inner_text().startswith("Nasdaq")); pg.keyboard.press("2"); pg.wait_for_timeout(1200); out("2 switches to 5 minutes", "5m" in pg.locator(".legend-name").inner_text())
    pg.keyboard.press("?"); out("? lists shortcuts", pg.locator(".modal", has_text="Keyboard shortcuts").count() == 1); pg.keyboard.press("Escape")
    out("no errors (drawing)", not pg.errs, str(pg.errs[:2])); b.close()


def signal(p, out):
    b, pg = ctx(p, 1440, 860)
    pg.locator(".bottom .tabs button", has_text="Signals").click(); pg.wait_for_selector(".sig"); pg.locator(".sig").nth(3).click(); pg.wait_for_selector(".detail"); pg.wait_for_timeout(900)
    out("list opens the signal with its reasons drawn", pg.evaluate("()=>window.__core.overlay.state.reasons.length>0&&!!window.__core.overlay.state.trade"))
    out("all six groups shown", pg.locator(".detail .group").count() == 6)
    pg.locator(".detail .copy").nth(1).click(); pg.wait_for_timeout(150); clip = pg.evaluate("()=>navigator.clipboard.readText()"); sl = pg.locator(".trow", has_text="Stop loss").locator(".strong").inner_text().replace(",", "")
    out("copy stop loss", clip == sl, f"{clip} / {sl}")
    pg.locator(".group-row").first.click(); out("group opens to its methods", pg.locator(".g-more li").count() > 0)
    pg.locator(".group .learn").first.click(); out("Learn explains the term", pg.locator(".modal", has_text="Trend").count() == 1); pg.keyboard.press("Escape")
    bad = pg.evaluate("()=>{const r=window.__core.overlay.lastRects.slice(-40);let n=0;for(let i=0;i<r.length;i++)for(let j=0;j<i;j++){const a=r[i],b=r[j];if(a.x<b.x+b.w-1&&b.x<a.x+a.w-1&&a.y<b.y+b.h-1&&b.y<a.y+a.h-1&&a.h<20&&b.h<20&&a.w<200&&b.w<200)n++}return n}"); out("no labels overlap", bad == 0, str(bad))
    pg.locator("text=Log my trade").click(); pg.locator(".modal .btn", has_text="Target").click(); pg.locator(".modal .btn", has_text="Calm").click(); pg.locator("text=Save trade").click(); pg.wait_for_selector(".toast"); out("trade logged from a signal", "saved" in pg.locator(".toast").inner_text().lower())
    pg.locator(".bottom .tabs button", has_text="Journal").click(); pg.wait_for_selector(".jr"); out("journal shows it with a result", "R" in pg.locator(".jr tr").first.inner_text())
    out("no errors (signal)", not pg.errs, str(pg.errs[:2])); b.close()


def phone(p, out):
    b, pg = ctx(p, 390, 844, True); OPEN["phone"] = [pg]; pg.set_default_timeout(9000)
    pg.locator(".corner-head").tap(); pg.wait_for_selector(".sheet"); h = lambda: pg.locator(".sheet").bounding_box()["height"]; pg.wait_for_timeout(300); h0 = h()
    out("corner opens the sheet at half height", 380 < h0 < 480, f"{h0:.0f}"); g = pg.locator(".grab").bounding_box(); cdp = pg.context.new_cdp_session(pg)
    def drag(dy):
        g = pg.locator(".grab").bounding_box(); x, y = g["x"] + g["width"] / 2, g["y"] + 12
        cdp.send("Input.dispatchTouchEvent", dict(type="touchStart", touchPoints=[dict(x=x, y=y)]))
        for i in range(1, 7): cdp.send("Input.dispatchTouchEvent", dict(type="touchMove", touchPoints=[dict(x=x, y=y + dy * i / 6)])); pg.wait_for_timeout(35)
        pg.wait_for_timeout(150)      # a finger stops before it lifts; an instant fling makes Chrome ignore the next tap
        cdp.send("Input.dispatchTouchEvent", dict(type="touchEnd", touchPoints=[])); pg.wait_for_timeout(450)
    drag(-150); out("drag up for full height", h() > 700, f"{h():.0f}"); drag(150); out("drag down to half", 380 < h() < 480, f"{h():.0f}"); drag(150); out("drag down again to close", pg.locator(".sheet").count() == 0)
    pg.locator(".ptabs button", has_text="Signals").tap(); pg.wait_for_selector(".sig"); pg.locator(".sig").first.tap(); pg.wait_for_selector(".sheet .detail"); out("tapping a signal opens it on the chart", True)
    small = pg.evaluate("()=>[...document.querySelectorAll('.ptabs button,.ptop button,.sheet .copy,.sheet .btn,.sheet .group-row')].filter(e=>{const r=e.getBoundingClientRect();return r.height&&r.height<32}).length"); out("touch targets are big enough", small == 0, str(small))
    pg.locator(".sheet-head .icon").tap(); pg.wait_for_timeout(1200); r0 = pg.evaluate(R)
    cdp.send("Input.dispatchTouchEvent", dict(type="touchStart", touchPoints=[dict(x=80, y=400)]))
    for i in range(1, 15): cdp.send("Input.dispatchTouchEvent", dict(type="touchMove", touchPoints=[dict(x=80 + i * 14, y=400)]))
    cdp.send("Input.dispatchTouchEvent", dict(type="touchEnd", touchPoints=[])); pg.wait_for_timeout(500); out("swipe moves the chart", pg.evaluate(R)["t"] < r0["t"] - 3 * 3600)
    pg.set_viewport_size(dict(width=844, height=390)); pg.wait_for_timeout(600); c = pg.locator(".chart").bounding_box(); out("landscape uses the space", c["width"] > 700 and c["height"] > 280, f'{c["width"]:.0f}x{c["height"]:.0f}')
    out("no errors (phone)", not pg.errs, str(pg.errs[:2])); b.close()


def run(f):
    rows = []
    with sync_playwright() as p:
        try: f(p, lambda n, ok, note="": rows.append((ok, n, note)))
        except Exception as e:
            for i, q in enumerate(OPEN.get(f.__name__, [])): q.screenshot(path=f"screenshots/fail-{f.__name__}.png")
            rows.append((False, f.__name__ + " stopped", str(e).split("\n")[0]))
    return rows


if __name__ == "__main__":
    import trycopy
    trycopy.start(8791)
    with ThreadPoolExecutor(4) as ex: rows = [r for x in ex.map(run, (paging, drawing, signal, phone)) for r in x]
    for ok, n, note in rows: print("ok  " if ok else "FAIL", n, note if not ok or note else "")
    print(sum(r[0] for r in rows), "of", len(rows), "passed")
