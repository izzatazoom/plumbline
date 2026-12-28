import { createChart, CandlestickSeries, HistogramSeries, LineSeries, CrosshairMode, LineStyle, type IChartApi, type ISeriesApi, type Time, type UTCTimestamp, type Logical, TickMarkType } from 'lightweight-charts'
import type { TF } from '../api'
import { TF_SEC } from '../api'
import { toChart } from '../time'
import { Overlay, type Palette, type UserShape } from './overlay'

export interface Bar { t: number; o: number; h: number; l: number; c: number; v: number | null }
export type Tool = 'cross' | 'line' | 'hline' | 'box' | 'measure'

export function palette(): Palette {
  const s = getComputedStyle(document.documentElement), g = (n: string) => s.getPropertyValue(n).trim()
  return { bg: g('--bg'), bg2: g('--bg-2'), text: g('--text'), text2: g('--text-2'), text3: g('--text-3'), line: g('--line'), line2: g('--line-2'), up: g('--up'), down: g('--down'), upT: g('--up-t'), downT: g('--down-t'), accent: g('--accent'), warn: g('--warn'), dark: document.documentElement.dataset.theme !== 'light' }
}
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const p2 = (n: number) => String(n).padStart(2, '0')

/** Thin wrapper around Lightweight Charts: candles, paging, drawing tools and the overlay. */
export class ChartCore {
  chart: IChartApi
  series: ISeriesApi<'Candlestick'>
  overlay = new Overlay()
  bars: Bar[] = []
  tf: TF = 'M15'
  hideDates = false
  tool: Tool = 'cross'
  onNeedOlder?: () => void
  onHover?: (b: Bar | null, prev: Bar | null) => void
  onPick?: (id: string) => void
  onShapes?: (s: UserShape[]) => void
  onToolDone?: () => void
  onRange?: (lo: number, hi: number) => void
  onSelect?: (id: string | null) => void
  private vol: ISeriesApi<'Histogram'>
  private lines: Record<string, ISeriesApi<'Line'>> = {}
  private ro: ResizeObserver
  private dead = false
  private last = 0
  private tail = 0

  private el: HTMLElement
  constructor(el: HTMLElement) {
    this.el = el
    const p = palette()
    this.chart = createChart(el, {
      autoSize: false, width: el.clientWidth, height: el.clientHeight,
      layout: { background: { color: p.bg }, textColor: p.text2, fontFamily: "'Inter Variable', Inter, system-ui, sans-serif", fontSize: 11, attributionLogo: true },
      grid: { vertLines: { color: p.line }, horzLines: { color: p.line } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: p.line, scaleMargins: { top: 0.12, bottom: 0.16 }, minimumWidth: 66 },
      timeScale: { borderColor: p.line, timeVisible: true, secondsVisible: false, rightOffset: 12, barSpacing: 7, minBarSpacing: 0.4, tickMarkFormatter: (t: Time, k: TickMarkType) => this.tick(t as number, k) },
      localization: { timeFormatter: (t: Time) => this.label(t as number) },
      kineticScroll: { mouse: true, touch: true },
      handleScroll: { vertTouchDrag: true }, handleScale: { axisDoubleClickReset: true },
    })
    this.vol = this.chart.addSeries(HistogramSeries, { priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false, visible: false })
    this.chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.86, bottom: 0.012 } })
    this.series = this.chart.addSeries(CandlestickSeries, { priceLineStyle: LineStyle.Dotted, priceLineWidth: 1 })
    this.overlay.pal = p
    this.series.attachPrimitive(this.overlay)
    this.theme()
    this.chart.subscribeCrosshairMove((e) => {
      if (!e.point || e.logical === undefined) return this.onHover?.(null, null)
      const i = Math.round(e.logical as number); this.onHover?.(this.bars[i] ?? null, this.bars[i - 1] ?? null)
    })
    this.chart.timeScale().subscribeVisibleLogicalRangeChange((r) => {
      if (!r || !this.bars.length) return
      if (r.from < 250) this.onNeedOlder?.()
      const now = performance.now(); if (now - this.last > 120) { this.last = now; this.range() }
      clearTimeout(this.tail); this.tail = window.setTimeout(() => !this.dead && this.range(), 160)
    })
    this.ro = new ResizeObserver(() => { if (!this.dead && el.clientWidth && el.clientHeight) this.chart.resize(el.clientWidth, el.clientHeight) })
    this.ro.observe(el)
    this.pointer()
  }
  private range() { const r = this.chart.timeScale().getVisibleLogicalRange(); if (!r || !this.bars.length) return; const n = this.bars.length - 1; this.onRange?.(this.bars[Math.max(0, Math.min(n, Math.floor(r.from)))].t, this.bars[Math.max(0, Math.min(n, Math.ceil(r.to)))].t) }
  destroy() { this.dead = true; clearTimeout(this.tail); this.ro.disconnect(); this.overlay.refresh = () => {}; this.chart.remove() }

  private tick(t: number, k: TickMarkType) {
    const d = new Date(t * 1000)
    if (this.hideDates) return k <= TickMarkType.DayOfMonth ? DOW[d.getUTCDay()] : `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`
    return k === TickMarkType.Year ? String(d.getUTCFullYear()) : k === TickMarkType.Month ? MON[d.getUTCMonth()] : k === TickMarkType.DayOfMonth ? String(d.getUTCDate()) : `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`
  }
  private label(t: number) {
    const d = new Date(t * 1000), hm = `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`
    if (this.hideDates) return `${DOW[d.getUTCDay()]} ${hm}`
    const dd = `${DOW[d.getUTCDay()]} ${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`
    return TF_SEC[this.tf] >= 86400 ? dd : `${dd}  ${hm}`
  }
  theme() {
    const p = palette(); this.overlay.pal = p
    this.chart.applyOptions({ layout: { background: { color: p.bg }, textColor: p.text2 }, grid: { vertLines: { color: p.dark ? '#1c212e' : '#f1f3f7' }, horzLines: { color: p.dark ? '#1c212e' : '#f1f3f7' } }, rightPriceScale: { borderColor: p.line }, timeScale: { borderColor: p.line }, crosshair: { vertLine: { color: p.text3, labelBackgroundColor: p.dark ? '#363c4b' : '#454c5e', width: 1, style: LineStyle.Dashed }, horzLine: { color: p.text3, labelBackgroundColor: p.dark ? '#363c4b' : '#454c5e', width: 1, style: LineStyle.Dashed } } })
    this.series.applyOptions({ upColor: p.up, downColor: p.down, wickUpColor: p.up, wickDownColor: p.down, borderVisible: false })
    this.colorVol()
  }
  private colorVol() { const p = this.overlay.pal; if (this.bars.length && this.vol.options().visible) this.vol.setData(this.bars.map((b) => ({ time: this.ct(b.t), value: b.v ?? 0, color: (b.c >= b.o ? p.up : p.down) + '55' }))) }
  private ct(t: number) { return toChart(t, this.tf) as UTCTimestamp }

  private sync(): void {
    const o = this.overlay; o.times = this.bars.map((b) => b.t); o.highs = this.bars.map((b) => b.h); o.lows = this.bars.map((b) => b.l); o.closes = this.bars.map((b) => b.c); o.tfSec = TF_SEC[this.tf]
    const seen: Bar[] = []; let prev = -1e18
    for (const b of this.bars) { const t = this.ct(b.t); if (t > prev) { seen.push(b); prev = t } }
    if (seen.length !== this.bars.length) { this.bars = seen; return this.sync() }
    this.series.setData(this.bars.map((b) => ({ time: this.ct(b.t), open: b.o, high: b.h, low: b.l, close: b.c })))
    this.colorVol()
  }
  setBars(bars: Bar[], tf: TF, digits: number, show = 130) {
    if (this.dead) return
    this.tf = tf; this.bars = bars; this.overlay.digits = digits
    this.series.applyOptions({ priceFormat: { type: 'price', precision: digits, minMove: 1 / 10 ** digits } })
    this.chart.applyOptions({ timeScale: { timeVisible: TF_SEC[tf] < 86400 } })
    this.sync()
    this.chart.priceScale('right').applyOptions({ autoScale: true })
    const w = this.el.clientWidth - 66, n = Math.min(show, Math.max(40, Math.floor(w / 7)))
    this.chart.timeScale().setVisibleLogicalRange({ from: bars.length - n, to: bars.length - 1 + Math.max(5, Math.round(n * .1)) })
    this.range()
  }
  /** Older candles go in front without moving what you are looking at. */
  prepend(older: Bar[]) {
    if (this.dead || !older.length) return
    const r = this.chart.timeScale().getVisibleLogicalRange()
    const before = this.bars.length; this.bars = [...older, ...this.bars]; this.sync()
    const add = this.bars.length - before
    if (r) this.chart.timeScale().setVisibleLogicalRange({ from: r.from + add, to: r.to + add })
  }
  update(b: Bar) {
    if (this.dead) return
    const n = this.bars.length, o = this.overlay
    if (n && b.t < this.bars[n - 1].t) return
    if (n && b.t === this.bars[n - 1].t) this.bars[n - 1] = b; else this.bars.push(b)
    const i = this.bars.length - 1; o.times[i] = b.t; o.highs[i] = b.h; o.lows[i] = b.l; o.closes[i] = b.c
    this.series.update({ time: this.ct(b.t), open: b.o, high: b.h, low: b.l, close: b.c })
    if (this.vol.options().visible) this.vol.update({ time: this.ct(b.t), value: b.v ?? 0, color: (b.c >= b.o ? o.pal.up : o.pal.down) + '55' })
  }
  setVolume(on: boolean) { if (this.vol.options().visible !== on) { this.vol.applyOptions({ visible: on }); this.colorVol() } }
  setLine(id: string, color: string, t: number[], v: (number | null)[] | null) {
    if (this.dead) return
    if (!v) { if (this.lines[id]) { this.chart.removeSeries(this.lines[id]); delete this.lines[id] } return }
    const s = (this.lines[id] ??= this.chart.addSeries(LineSeries, { lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }))
    s.applyOptions({ color, autoscaleInfoProvider: () => null })
    const have = new Set(this.bars.map((b) => b.t)); let prev = -1
    s.setData(t.flatMap((x, i) => { const c = this.ct(x); if (v[i] === null || !have.has(x) || c <= prev) return []; prev = c; return [{ time: c, value: v[i]! }] }))
  }
  focus(t: number, back = 70, ahead = 45) { if (this.dead) return; const i = this.overlay.index(t); this.chart.priceScale('right').applyOptions({ autoScale: true }); this.chart.timeScale().setVisibleLogicalRange({ from: i - back, to: i + ahead }) }
  reset() { this.chart.priceScale('right').applyOptions({ autoScale: true }); this.chart.timeScale().scrollToPosition(12, true) }
  atEnd() { const r = this.chart.timeScale().getVisibleLogicalRange(); return !r || r.to >= this.bars.length - 1 }
  toEnd() { this.chart.priceScale('right').applyOptions({ autoScale: true }); this.chart.timeScale().scrollToPosition(12, true) }

  // ------------------------------------------------------------ pointer: signals and drawing tools
  setTool(t: Tool) { this.tool = t; const free = t === 'cross'; this.chart.applyOptions({ handleScroll: free ? { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: true } : false, handleScale: free ? { mouseWheel: true, pinch: true, axisPressedMouseMove: true, axisDoubleClickReset: true } : false }); this.el.style.cursor = free ? '' : 'crosshair' }
  private pointer() {
    const pos = (e: PointerEvent) => { const r = this.el.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top } }
    const pt = (x: number, y: number) => ({ t: this.overlay.timeAt(x), p: this.series.coordinateToPrice(y) as number })
    let draft: UserShape | null = null, down = { x: 0, y: 0, at: 0 }
    this.el.addEventListener('pointerdown', (e) => {
      const { x, y } = pos(e); down = { x, y, at: e.timeStamp }
      if (this.tool === 'cross' || x > this.el.clientWidth - 66) return
      e.preventDefault()
      const p = pt(x, y); if (p.p === null) return
      if (this.tool === 'hline') { this.commit({ id: crypto.randomUUID?.() ?? String(Date.now()), kind: 'hline', a: p, b: p }); return }
      if (!draft) draft = { id: crypto.randomUUID?.() ?? String(Date.now()), kind: this.tool, a: p, b: p }
      try { this.el.setPointerCapture(e.pointerId) } catch { /* synthetic events have no capture */ }
    }, true)
    this.el.addEventListener('pointermove', (e) => { if (!draft) return; const { x, y } = pos(e), p = pt(x, y); if (p.p !== null) { draft = { ...draft, b: p }; this.overlay.set({ draft }) } }, true)
    this.el.addEventListener('pointerup', (e) => {
      const { x, y } = pos(e), moved = Math.hypot(x - down.x, y - down.y)
      if (draft) {
        const far = Math.hypot(this.overlay.x(draft.b.t) - this.overlay.x(draft.a.t), (this.overlay.y(draft.b.p) ?? 0) - (this.overlay.y(draft.a.p) ?? 0))
        if (far > 6) { const d = draft; draft = null; this.commit(d) }       // drag, or click then click
        return
      }
      if (this.tool !== 'cross' || moved > 6 || e.timeStamp - down.at > 500) return
      const m = this.overlay.markerRects.find(({ r }) => x > r.x - 6 && x < r.x + r.w + 6 && y > r.y - 8 && y < r.y + r.h + 8)
      if (m) { this.onPick?.(m.id); return }
      const s = this.overlay.shapeAt(x, y)
      if (s !== this.overlay.state.selected) { this.overlay.set({ selected: s }); this.onSelect?.(s) }
    }, true)
  }
  private commit(s: UserShape) {
    if (s.kind === 'measure') this.overlay.set({ draft: s })          // a measurement stays until the next action, but is not saved
    else { this.overlay.set({ draft: null, shapes: [...this.overlay.state.shapes, s] }); this.onShapes?.(this.overlay.state.shapes) }
    this.onToolDone?.()
  }
  removeShape(id: string) { this.overlay.set({ shapes: this.overlay.state.shapes.filter((x) => x.id !== id), selected: null }); this.onShapes?.(this.overlay.state.shapes); this.onSelect?.(null) }
}
export type LogicalIndex = Logical
