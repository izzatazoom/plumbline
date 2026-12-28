"""Smoothness test: 10,000 candles, every layer on, a signal selected, phone-size screen, processor slowed 4x.
Drags and zooms the chart and measures every frame. Run while the app is running: python tools/smooth.py"""
import json, sys
from playwright.sync_api import sync_playwright

SLOW = int(sys.argv[1]) if len(sys.argv) > 1 else 4
layers = {k: True for k in "signals levels sessions averages vwap volume old r_trend r_smart r_liquidity r_volume".split()}
REC = "()=>{window.__f=[];let l=performance.now();const g=t=>{window.__f.push(t-l);l=t;window.__r=requestAnimationFrame(g)};window.__r=requestAnimationFrame(t=>{l=t;window.__r=requestAnimationFrame(g)})}"
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    c = b.new_context(viewport=dict(width=390, height=844), device_scale_factor=3, is_mobile=True, has_touch=True)
    c.add_init_script(f"localStorage.setItem('pl.toured','1');localStorage.setItem('pl.tf','M30');localStorage.setItem('pl.layers','{json.dumps(layers)}')")
    pg = c.new_page()
    pg.goto("http://localhost:8765/?debug=1"); pg.wait_for_selector(".chart-busy", state="detached", timeout=30000); pg.wait_for_timeout(1000)
    n = pg.evaluate("""async()=>{const r=await(await fetch('/api/candles?symbol=XAUUSD&tf=M30&limit=10000')).json();const k=window.__core;k.setBars(r.t.map((t,i)=>({t,o:r.o[i],h:r.h[i],l:r.l[i],c:r.c[i],v:r.v[i]})),'M30',2);return k.bars.length}""")
    pg.wait_for_timeout(1500)
    cdp = c.new_cdp_session(pg); cdp.send("Emulation.setCPUThrottlingRate", dict(rate=SLOW))
    print(f"{n} candles, processor slowed {SLOW}x")
    for name, visible in (("70 candles in view", 70), ("400 in view", 400), ("all 10,000 in view", 10000)):
        pg.evaluate("(v)=>{const k=window.__core,n=k.bars.length;k.chart.timeScale().setVisibleLogicalRange({from:n-v,to:n+5})}", visible); pg.wait_for_timeout(700)
        pg.evaluate(REC)
        t = lambda kind, x, y: cdp.send("Input.dispatchTouchEvent", dict(type=kind, touchPoints=[] if kind == "touchEnd" else [dict(x=x, y=y)]))
        for _ in range(2):
            t("touchStart", 90, 400)
            for i in range(45): t("touchMove", 90 + i * 5, 400 + (i % 7))
            t("touchEnd", 0, 0); pg.wait_for_timeout(250)
        f = pg.evaluate("()=>{cancelAnimationFrame(window.__r);return window.__f}")
        f = sorted(f); q = lambda z: f[min(len(f) - 1, int(z * len(f)))]
        print(f"{name}: {1000 * len(f) / sum(f):.0f} frames a second, typical {q(.5):.1f} ms, slowest 5% {q(.95):.1f} ms, worst {f[-1]:.0f} ms")
    b.close()
