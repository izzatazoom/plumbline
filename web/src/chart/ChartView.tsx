import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowRightToLine, Trash2 } from 'lucide-react'
import { ChartCore, type Bar } from './core'
import type { Marker, Shade, TradeBox } from './overlay'
import { api, get, TF_LABEL, TF_SEC, type Level, type Page, type Signal } from '../api'
import { useApp, type Layer } from '../store'
import { countdown, price } from '../time'
import { MARKET } from '../ui/bits'

const toBars = (p: Page): Bar[] => p.t.map((t, i) => ({ t, o: p.o[i], h: p.h[i], l: p.l[i], c: p.c[i], v: p.v[i] }))
export const boxOf = (s: Signal): TradeBox => ({ dir: s.dir, t0: s.t - TF_SEC[s.tf], t1: s.exit_t || s.flat, entry: s.entry, stop: s.stop, t1p: s.t1, t2p: s.t2, single: s.single, tp: s.tp })

export function Legend({ bar, prev, digits }: { bar: Bar | null; prev: Bar | null; digits: number }) {
  if (!bar) return null
  const base = prev?.c ?? bar.o, d = bar.c - base, k = d >= 0 ? 'up' : 'down'
  return <div className="ohlc">{(['o', 'h', 'l', 'c'] as const).map((x) => <span key={x}><i>{x.toUpperCase()}</i><b className={k}>{price(bar[x], digits)}</b></span>)}<b className={k}>{d >= 0 ? '+' : '−'}{price(Math.abs(d), digits)} ({((d / base) * 100).toFixed(2)}%)</b></div>
}

export function ChartView({ mobile, reserve }: { mobile: boolean; reserve?: { x: number; y: number; w: number; h: number }[] }) {
  const { sym, tf, layers, tool, sel, theme, app, rev } = useApp()
  const el = useRef<HTMLDivElement>(null), core = useRef<ChartCore | null>(null)
  const [hover, setHover] = useState<[Bar | null, Bar | null]>([null, null]), [last, setLast] = useState<[Bar | null, Bar | null]>([null, null])
  const [busy, setBusy] = useState(true), [err, setErr] = useState(''), [end, setEnd] = useState(true), [shape, setShape] = useState<string | null>(null)
  const st = useRef({ more: true, loading: false, key: '', shades: [] as Shade[], span: [0, 0], sigs: [] as Signal[], sigSpan: [0, 0], curveSpan: [0, 0], lv: 0 })
  const digits = app?.markets[sym]?.spec.digits ?? 2, key = sym + tf

  const markers = useCallback(() => {
    const { sigs } = st.current, s = useApp.getState()
    if (!s.layers.signals) return core.current?.overlay.set({ markers: [] })
    const list = [...sigs]; if (s.sel && s.sel.symbol === s.sym && !list.some((x) => x.id === s.sel!.id)) list.push(s.sel)
    const newest = Math.max(0, ...list.map((x) => x.t))
    core.current?.overlay.set({ markers: list.map((x): Marker => ({ id: x.id, t: x.t - TF_SEC[x.tf], dir: x.dir, grade: x.grade, result: x.result, faded: x.t < newest && x.id !== s.sel?.id, selected: x.id === s.sel?.id })) })
  }, [])

  /** Everything that depends on the visible time range: sessions, signals, average lines. */
  const extras = useCallback(async (lo: number, hi: number, force = false) => {
    const c = core.current, s = useApp.getState(), z = st.current, k = s.sym + s.tf
    if (!c || !c.bars.length || z.key !== k) return
    const pad = (hi - lo) * 1.5, a = Math.round(lo - pad), b = Math.round(hi + pad)
    const need = (sp: number[]) => force || lo < sp[0] || hi > sp[1]
    const jobs: Promise<unknown>[] = []
    if (TF_SEC[s.tf] <= 3600 && need(z.span)) { z.span = [a, b]; jobs.push(get<Shade[]>('/sessions', { lo: a, hi: b + 86400 }).then((r) => { if (z.key === k) { z.shades = r; c.overlay.set({ sessions: useApp.getState().layers.sessions ? r : [] }) } })) }
    if (need(z.sigSpan)) { z.sigSpan = [a, b]; jobs.push(get<Signal[]>('/signals', { symbol: s.sym, kind: s.app?.status.kind === 'practice' ? 'practice' : 'backtest,live', lo: a, hi: b, limit: 1500 }).then((r) => { if (z.key === k) { z.sigs = s.layers.old ? r : r.slice(0, 60); markers() } })) }
    if ((s.layers.averages || s.layers.vwap) && need(z.curveSpan)) {
      z.curveSpan = [a, b]
      jobs.push(get('/curves', { symbol: s.sym, tf: s.tf, lo: a, hi: Math.min(b, c.bars[c.bars.length - 1].t) }).then((r) => { if (z.key !== k) return; const l = useApp.getState().layers, p = c.overlay.pal; c.setLine('e20', p.warn, r.t, l.averages ? r.ema20 : null); c.setLine('e50', '#b07fd8', r.t, l.averages ? r.ema50 : null); c.setLine('vwap', p.accent, r.t, l.vwap ? r.vwap : null) }))
    }
    const mid = Math.min(hi, c.bars[c.bars.length - 1].t + TF_SEC[s.tf]), slot = Math.floor(mid / 14400)
    if (slot !== z.lv && !s.sel) { z.lv = slot; jobs.push(get<Level[]>('/levels', { symbol: s.sym, t: mid }).then((r) => { if (z.key === k && !useApp.getState().sel) c.overlay.set({ levels: useApp.getState().layers.levels ? r.slice(0, 5) : [] }) })) }
    await Promise.allSettled(jobs)
  }, [markers])

  useEffect(() => {
    const c = new ChartCore(el.current!); core.current = c; if (import.meta.env.DEV || location.search.includes('debug')) (window as any).__core = c
    let raf = 0, tm = 0
    c.onHover = (b, p) => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => setHover([b, p])) }
    c.onRange = (lo, hi) => { setEnd(c.atEnd()); clearTimeout(tm); tm = window.setTimeout(() => extras(lo, hi), 140) }
    c.onPick = (id) => { const s = useApp.getState(); s.pick(id, st.current.sigs.find((x) => x.id === id)?.kind, false) }
    c.onShapes = (s) => api(`/drawings?symbol=${useApp.getState().sym}`, s).catch((e) => useApp.getState().say(e.message))
    c.onToolDone = () => useApp.setState({ tool: 'cross' })
    c.onSelect = setShape
    c.onNeedOlder = async () => {
      const z = st.current, s = useApp.getState(), k = s.sym + s.tf
      if (z.loading || !z.more || z.key !== k || !c.bars.length) return
      z.loading = true
      try { const p = await get<Page>('/candles', { symbol: s.sym, tf: s.tf, before: c.bars[0].t, limit: 2000 }); if (z.key === k) { z.more = p.more; c.prepend(toBars(p)) } } catch { /* tried again on the next scroll */ } finally { z.loading = false }
    }
    return () => { cancelAnimationFrame(raf); clearTimeout(tm); c.destroy() }
  }, [extras])

  // load a market and timeframe
  useEffect(() => {
    if (!app) return
    let on = true; const c = core.current!, z = st.current
    setBusy(true); setErr(''); z.key = ''; z.more = true
    const s = useApp.getState().sel, tgt = s && s.symbol === sym ? s.t : null, sec = TF_SEC[tf]
    const span = tgt ? { before: tgt + Math.max(sec * 400, 4 * 86400), limit: 1600 } : { limit: 1500 }
    Promise.all([get<Page>('/candles', { symbol: sym, tf, ...span }), get('/drawings', { symbol: sym })]).then(([p, d]) => {
      if (!on) return
      const b = toBars(p); Object.assign(z, { key, more: p.more, span: [0, 0], sigSpan: [0, 0], curveSpan: [0, 0], lv: 0, sigs: [] })
      c.overlay.set({ sessions: [], markers: [], levels: [], shapes: d, draft: null, selected: null })
      for (const id of ['e20', 'e50', 'vwap']) c.setLine(id, '#fff', [], null)
      c.setBars(b, tf, digits, mobile ? 70 : 150)
      if (tgt && b.length && tgt < b[b.length - 1].t) c.focus(tgt - sec)
      setLast([b[b.length - 1], b[b.length - 2]]); setBusy(false)
    }, (e) => { if (on) { setErr(e.message); setBusy(false) } })
    return () => { on = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, !!app])

  // selected signal: trade box, reasons and its own key levels
  useEffect(() => {
    const c = core.current; if (!c) return
    const mine = sel && sel.symbol === sym
    const on = (l: string) => layers[('r_' + l) as Layer] !== false
    c.overlay.set({ trade: mine ? boxOf(sel) : null, reasons: mine && TF_SEC[tf] <= TF_SEC[sel.tf] * 4 ? (sel.explain?.drawings ?? []).filter((d) => on(d.layer)) : [] })
    if (mine && sel.explain) { c.overlay.set({ levels: layers.levels ? sel.explain.levels.slice(0, 5) : [] }); st.current.lv = 0
      const b = c.bars
      if (b.length && st.current.key === key) {
        if (sel.t < b[0].t || sel.t > b[b.length - 1].t + 90 * 86400) return
        const r = c.chart.timeScale().getVisibleLogicalRange(), i = c.overlay.index(sel.t)
        if (r && (i < r.from + 12 || i > r.to - 12)) c.focus(sel.t - TF_SEC[tf], mobile ? 34 : 70, mobile ? 24 : 45)
      }
    }
    markers()
    if (!mine) { const r = c.chart.timeScale().getVisibleLogicalRange(); if (r && c.bars.length) { const n = c.bars.length - 1; extras(c.bars[Math.max(0, Math.floor(r.from))]?.t ?? c.bars[0].t, c.bars[Math.min(n, Math.ceil(r.to))]?.t ?? c.bars[n].t) } }
  }, [sel, layers, busy, sym, tf, key, markers, extras, mobile])
  // a signal outside the loaded candles: load around it
  useEffect(() => {
    const c = core.current; if (!c || !sel || sel.symbol !== sym || busy || st.current.key !== key || !c.bars.length) return
    if (sel.t >= c.bars[0].t && sel.t <= c.bars[c.bars.length - 1].t + TF_SEC[tf] * 3) return
    get<Page>('/candles', { symbol: sym, tf, before: sel.t + Math.max(TF_SEC[tf] * 400, 4 * 86400), limit: 1600 }).then((p) => { st.current.more = p.more; c.setBars(toBars(p), tf, digits); c.focus(sel.t - TF_SEC[tf]); Object.assign(st.current, { span: [0, 0], sigSpan: [0, 0], curveSpan: [0, 0] }) }).catch(() => {})
  }, [sel, busy, sym, tf, key, digits])

  useEffect(() => { const c = core.current; if (!c) return; c.setVolume(layers.volume); c.overlay.set({ sessions: layers.sessions ? st.current.shades : [] }); if (!layers.levels) c.overlay.set({ levels: [] }); if (!layers.averages) { c.setLine('e20', '', [], null); c.setLine('e50', '', [], null) } if (!layers.vwap) c.setLine('vwap', '', [], null)
    const r = c.chart.timeScale().getVisibleLogicalRange(); if (r && c.bars.length) { const n = c.bars.length - 1, g = (i: number) => c.bars[Math.max(0, Math.min(n, Math.round(i)))].t; st.current.lv = 0; extras(g(r.from), g(r.to), true) } }, [layers, extras, rev])
  useEffect(() => { core.current?.setTool(tool); if (tool !== 'cross') core.current?.overlay.set({ draft: null, selected: null }) }, [tool])
  useEffect(() => { core.current?.theme(); core.current?.overlay.refresh() }, [theme])
  useEffect(() => { core.current?.overlay.set({ reserve: reserve ?? [] }) }, [reserve])

  // live prices: extend the newest candle, and count down to its close
  useEffect(() => {
    const f = (e: Event) => {
      const m = (e as CustomEvent).detail, c = core.current, s = useApp.getState()
      if (!c || !c.bars.length || m.symbol !== s.sym || st.current.key !== s.sym + s.tf) return
      const sec = TF_SEC[s.tf], b = c.bars[c.bars.length - 1]
      if (m.type === 'tick' && sec <= 3600) {
        const t = Math.floor(m.t / sec) * sec
        if (t < b.t || t - b.t > 40 * sec) return
        const n: Bar = t === b.t ? { ...b, h: Math.max(b.h, m.bid), l: Math.min(b.l, m.bid), c: m.bid } : { t, o: m.bid, h: m.bid, l: m.bid, c: m.bid, v: null }
        c.update(n); setLast([n, c.bars[c.bars.length - 2]])
      } else if (m.type === 'minute') get<Page>('/candles', { symbol: s.sym, tf: s.tf, after: c.bars[Math.max(0, c.bars.length - 3)].t }).then((p) => toBars(p).forEach((x) => c.update(x))).catch(() => {})
    }
    const iv = setInterval(() => {
      const c = core.current, s = useApp.getState(); if (!c) return
      const state = s.app?.status.state, t = s.ticks[s.sym]; if (!t || !c.bars.length || (state !== 'live' && state !== 'playback')) { if (c.overlay.countdown) { c.overlay.countdown = null; c.overlay.refresh() } return }
      const sec = TF_SEC[s.tf]; c.overlay.countdown = sec <= 14400 ? countdown(sec - ((state === 'live' ? Date.now() / 1000 : t.t) % sec)) : null; c.overlay.refresh()
    }, 1000)
    addEventListener('pl-live', f); return () => { removeEventListener('pl-live', f); clearInterval(iv) }
  }, [])
  useEffect(() => { const f = (e: KeyboardEvent) => { if ((e.key === 'Delete' || e.key === 'Backspace') && shape && !(e.target as HTMLElement).closest('input,textarea')) core.current?.removeShape(shape); if (e.key === 'Escape') { core.current?.overlay.set({ draft: null, selected: null }); setShape(null) } }; const g = () => { const c = core.current; if (c) { c.overlay.set({ shapes: [], draft: null, selected: null }); c.onShapes?.([]) } }; addEventListener('keydown', f); addEventListener('pl-clear', g); return () => { removeEventListener('keydown', f); removeEventListener('pl-clear', g) } }, [shape])

  const [b, p] = hover[0] ? hover : last
  return <div className="chart-wrap">
    <div ref={el} className="chart" aria-label={`${MARKET[sym]} ${TF_LABEL[tf]} chart`} />
    <div className="legend">{!mobile && <div className="legend-name">{MARKET[sym]}<span>{sym}</span><span>{TF_LABEL[tf]}</span></div>}<Legend bar={b} prev={p} digits={digits} /></div>
    {busy && <div className="chart-busy" aria-label="Loading prices"><span /></div>}
    {err && <div className="chart-err"><strong>Prices did not load</strong><p>{err}</p></div>}
    {!end && !busy && <button className="to-end icon" onClick={() => core.current?.toEnd()} aria-label="Go to the newest candle" title="Go to the newest candle"><ArrowRightToLine size={17} /></button>}
    {shape && <button className="btn shape-del" onClick={() => core.current?.removeShape(shape)}><Trash2 size={15} />Delete drawing</button>}
  </div>
}
