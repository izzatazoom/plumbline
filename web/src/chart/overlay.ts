import type { IChartApi, ISeriesApi, ISeriesPrimitive, IPrimitivePaneView, ISeriesPrimitiveAxisView, Logical, SeriesAttachedParameter, Time, AutoscaleInfo } from 'lightweight-charts'
import type { Drawing, Level } from '../api'

export interface Marker { id: string; t: number; dir: number; grade: string; result: string; faded: boolean; selected: boolean }
export interface TradeBox { dir: number; t0: number; t1: number; entry: number; stop: number; t1p: number; t2p: number; single: boolean; tp: number; faded?: boolean }
export interface UserShape { id: string; kind: 'line' | 'hline' | 'box' | 'measure'; a: { t: number; p: number }; b: { t: number; p: number } }
export interface Shade { a: number; b: number; s: number }
export interface OverlayState {
  sessions: Shade[]; levels: Level[]; markers: Marker[]; trade: TradeBox | null; reasons: Drawing[]; shapes: UserShape[]; draft: UserShape | null; selected: string | null
  reserve: { x: number; y: number; w: number; h: number }[]
}
export interface Palette { bg: string; bg2: string; text: string; text2: string; text3: string; line: string; line2: string; up: string; down: string; upT: string; downT: string; accent: string; warn: string; dark: boolean }
export const SESSION = ['Asia', 'London', 'New York']
const SESSION_RGB = ['122,132,160', '74,140,255', '217,164,65']
type Rect = { x: number; y: number; w: number; h: number }
const hits = (a: Rect, b: Rect) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y
const alpha = (hex: string, a: number) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})` }
const FONT = "'Inter Variable', Inter, system-ui, sans-serif"

/** One primitive draws everything on top of the candles, so it can guarantee that labels never collide. */
export class Overlay implements ISeriesPrimitive<Time> {
  state: OverlayState = { sessions: [], levels: [], markers: [], trade: null, reasons: [], shapes: [], draft: null, selected: null, reserve: [] }
  /** Candle open times in UTC, in the same order as the series. */
  times: number[] = []
  highs: number[] = []
  lows: number[] = []
  closes: number[] = []
  tfSec = 900
  digits = 2
  pal!: Palette
  countdown: string | null = null
  markerRects: { id: string; r: Rect }[] = []
  private chart!: IChartApi
  private series!: ISeriesApi<'Candlestick'>
  private req = () => {}
  private views: IPrimitivePaneView[]

  constructor() {
    const v = (z: 'bottom' | 'normal' | 'top', f: (c: CanvasRenderingContext2D, w: number, h: number) => void): IPrimitivePaneView => ({
      zOrder: () => z,
      renderer: () => ({ draw: (t) => t.useMediaCoordinateSpace(({ context, mediaSize }) => { context.save(); f(context, mediaSize.width, mediaSize.height); context.restore() }) }),
    })
    this.views = [v('bottom', (c, w, h) => this.under(c, w, h)), v('top', (c, w, h) => this.over(c, w, h))]
  }
  attached(p: SeriesAttachedParameter<Time>) { this.chart = p.chart as IChartApi; this.series = p.series as ISeriesApi<'Candlestick'>; this.req = p.requestUpdate }
  paneViews() { return this.views }
  priceAxisViews(): ISeriesPrimitiveAxisView[] {
    if (!this.countdown || !this.closes.length) return []
    const y = this.series.priceToCoordinate(this.closes[this.closes.length - 1])
    if (y === null) return []
    return [{ coordinate: () => y + 19, text: () => `\u2007${this.countdown}\u2007\u2007`, textColor: () => this.pal.text2, backColor: () => this.pal.bg2 }]
  }
  /** Keep the selected trade's levels in view. */
  autoscaleInfo(a: Logical, b: Logical): AutoscaleInfo | null {
    const t = this.state.trade
    if (!t) return null
    const i = this.index(t.t0), j = this.index(t.t1)
    if (j < a || i > b) return null
    const p = [t.stop, t.single ? t.tp : t.t2p]
    return { priceRange: { minValue: Math.min(...p), maxValue: Math.max(...p) } }
  }
  set(s: Partial<OverlayState>) { Object.assign(this.state, s); this.req() }
  refresh() { this.req() }

  /** Position of any time as a candle index, including times between candles and in the future. */
  index(t: number) {
    const a = this.times
    if (!a.length) return 0
    if (t >= a[a.length - 1]) return a.length - 1 + (t - a[a.length - 1]) / this.tfSec
    if (t <= a[0]) return (t - a[0]) / this.tfSec
    let lo = 0, hi = a.length - 1
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (a[m] <= t) lo = m; else hi = m }
    return lo + Math.min(1, (t - a[lo]) / (a[hi] - a[lo]))
  }
  private scale() { const ts = this.chart.timeScale(); const a = ts.logicalToCoordinate(0 as Logical) ?? 0, b = ts.logicalToCoordinate(1 as Logical) ?? 1; return { a, k: b - a } }
  x(t: number) { const { a, k } = this.scale(); return a + this.index(t) * k }
  y(p: number) { return this.series.priceToCoordinate(p) }
  timeAt(x: number) { const { a, k } = this.scale(); const i = Math.round((x - a) / k), n = this.times.length; return i < 0 ? this.times[0] : i >= n ? this.times[n - 1] + (i - n + 1) * this.tfSec : this.times[i] }

  // ------------------------------------------------------------ below the candles
  private under(c: CanvasRenderingContext2D, w: number, h: number) {
    if (!this.times.length || !this.pal) return
    const { pal, state: s } = this, { a, k } = this.scale(), X = (t: number) => a + this.index(t) * k - k / 2
    if (this.tfSec <= 3600) for (const q of s.sessions) {
      const x0 = X(q.a), x1 = X(q.b)
      if (x1 < 0 || x0 > w) continue
      c.fillStyle = `rgba(${SESSION_RGB[q.s]},${pal.dark ? 0.045 : 0.06})`
      c.fillRect(x0, 0, x1 - x0, h)
      c.fillStyle = `rgba(${SESSION_RGB[q.s]},.7)`
      c.fillRect(x0 + 1, h - 2, x1 - x0 - 2, 2)
    }
    const t = s.trade
    if (t) {
      const x0 = Math.max(-2, X(t.t0) + k), x1 = Math.min(w + 2, Math.max(X(t.t1) + k, X(t.t0) + 9 * k)), e = this.y(t.entry), sl = this.y(t.stop), tp = this.y(t.single ? t.tp : t.t2p)
      if (e !== null && sl !== null && tp !== null && x1 > 0 && x0 < w) {
        const f = t.faded ? 0.55 : 1
        c.fillStyle = alpha(pal.down, 0.15 * f); c.fillRect(x0, Math.min(e, sl), x1 - x0, Math.abs(sl - e))
        c.fillStyle = alpha(pal.up, 0.14 * f); c.fillRect(x0, Math.min(e, tp), x1 - x0, Math.abs(tp - e))
        c.strokeStyle = alpha(pal.down, 0.55); c.strokeRect(x0 + .5, Math.min(e, sl) + .5, x1 - x0, Math.abs(sl - e))
        c.strokeStyle = alpha(pal.up, 0.55); c.strokeRect(x0 + .5, Math.min(e, tp) + .5, x1 - x0, Math.abs(tp - e))
      }
    }
    for (const d of s.reasons) {
      if (d.kind !== 'zone' && d.kind !== 'range') continue
      const y0 = this.y(d.top!), y1 = this.y(d.bottom!)
      if (y0 === null || y1 === null) continue
      const x0 = X(d.t1!), x1 = X(d.t2!) + k * 1.5, col = d.kind === 'zone' ? pal.accent : pal.warn
      c.fillStyle = alpha(col, d.kind === 'zone' ? 0.17 : 0.07); c.fillRect(x0, y0, x1 - x0, Math.max(2, y1 - y0))
      c.strokeStyle = alpha(col, 0.75); c.lineWidth = 1; c.setLineDash(d.kind === 'range' ? [4, 3] : []); c.strokeRect(x0 + .5, y0 + .5, x1 - x0, Math.max(2, y1 - y0)); c.setLineDash([])
    }
  }

  // ------------------------------------------------------------ above the candles
  private over(c: CanvasRenderingContext2D, w: number, h: number) {
    const n = this.times.length
    if (!n || !this.pal) return
    const { pal, state: s } = this, { a, k } = this.scale(), X = (t: number) => a + this.index(t) * k
    const used: Rect[] = [...s.reserve, { x: 0, y: h - 36, w: 50, h: 36 }]      // the last one is the chart maker's logo
    // the current price and the last few candles always stay clear
    const lx = a + (n - 1) * k, ly = this.y(this.closes[n - 1])
    if (ly !== null) used.push({ x: lx - 3 * k - 4, y: ly - 9, w: 3 * k + 14, h: 18 }, { x: w - 34, y: ly - 9, w: 34, h: 18 })
    c.textBaseline = 'middle'
    const levelY = s.levels.map((l) => this.y(l.price)).filter((y) => y !== null) as number[]
    const onCandle = (r: Rect) => {
      for (let i = Math.max(0, Math.floor((r.x - a) / k)); i <= Math.min(n - 1, Math.ceil((r.x + r.w - a) / k)); i++) {
        const y0 = this.y(this.highs[i]), y1 = this.y(this.lows[i])
        if (y0 !== null && y1 !== null && y0 < r.y + r.h && y1 > r.y) return true
      }
      return false
    }
    const text = (str: string, x: number, y: number, o: { col: string; bg?: string; bold?: boolean; align?: 'left' | 'right' | 'center'; size?: number; tries?: number[]; shiftX?: number[]; border?: string; clear?: boolean; own?: number }) => {
      c.font = `${o.bold ? 600 : 500} ${o.size ?? 11}px ${FONT}`
      const pad = o.bg ? 6 : 2, tw = c.measureText(str).width + pad * 2, th = o.bg ? 18 : 14
      const x0 = o.align === 'right' ? x - tw : o.align === 'center' ? x - tw / 2 : x
      // first choice: a spot that covers no candle; second choice: any free spot
      for (const strict of o.clear ? [true, false] : [false]) for (const dx of o.shiftX ?? [0]) for (const dy of o.tries ?? [0]) {
        const r = { x: Math.min(Math.max(x0 + dx, 2), w - tw - 2), y: Math.min(Math.max(y + dy - th / 2, 2), h - th - 6), w: tw, h: th }
        if (used.some((u) => hits(r, u)) || (strict && onCandle(r))) continue
        if (o.own !== undefined && levelY.some((q) => Math.abs(q - o.own!) > 1 && q > r.y + 1 && q < r.y + r.h - 1)) continue
        used.push(r)
        if (o.bg) { c.fillStyle = o.bg; c.beginPath(); c.roundRect(r.x, r.y, r.w, r.h, 3); c.fill(); if (o.border) { c.strokeStyle = o.border; c.lineWidth = 1; c.stroke() } }
        else { c.strokeStyle = pal.bg; c.lineWidth = 3; c.lineJoin = 'round'; c.textAlign = 'left'; c.strokeText(str, r.x + pad, r.y + th / 2 + .5) }
        c.fillStyle = o.col; c.textAlign = 'left'; c.fillText(str, r.x + pad, r.y + th / 2 + .5)
        return r
      }
      return null
    }
    const line = (x0: number, y0: number, x1: number, y1: number, col: string, dash: number[] = [], lw = 1) => { c.strokeStyle = col; c.lineWidth = lw; c.setLineDash(dash); c.beginPath(); c.moveTo(x0, y0); c.lineTo(x1, y1); c.stroke(); c.setLineDash([]) }
    const crisp = (v: number) => Math.round(v) + .5

    // trade tags come first: they matter most, so they get the best positions
    const t = s.trade
    if (t) {
      const x0 = X(t.t0) + k / 2, x1 = Math.max(X(t.t1) + k / 2, X(t.t0) + 8.5 * k), tx = Math.min(x1 + 5, w - 4)
      const tag = (p: number, name: string, bg: string, col: string, border?: string) => {
        const y = this.y(p)
        if (y === null || y < -20 || y > h + 20) return
        const near = x1 + 130 > w
        text(`${name} ${p.toFixed(this.digits)}`, near ? Math.min(x1, w) - 5 : tx, y, { col, bg, bold: true, border, align: near ? 'right' : 'left', tries: near ? [-11, 11, -30, 30] : [0, -19, 19, -38, 38] })
      }
      const e = this.y(t.entry)
      if (x1 > 0 && x0 < w) {
        if (e !== null) line(x0, crisp(e), x1, crisp(e), pal.text2)
        const y1 = this.y(t.t1p)
        if (!t.single && y1 !== null) line(x0, crisp(y1), x1, crisp(y1), alpha(pal.up, .9), [4, 3])
        tag(t.stop, 'Stop', pal.down, '#fff')
        tag(t.single ? t.tp : t.t2p, t.single ? 'Target' : 'Target 2', pal.up, '#fff')
        if (!t.single) tag(t.t1p, 'Target 1', pal.bg2, pal.upT, alpha(pal.up, .8))
        tag(t.entry, 'Entry', pal.bg2, pal.text, pal.line2)
      }
    }

    // the reasons for the selected signal
    for (const d of s.reasons) {
      const col = d.dir > 0 ? pal.upT : pal.downT, side = d.dir > 0 ? 1 : -1
      if (d.kind === 'curve') {
        c.strokeStyle = d.layer === 'volume' ? pal.accent : pal.warn; c.lineWidth = 1.5; c.beginPath()
        let on = false, ex = 0, ey = 0
        for (const [tt, p] of d.points!) { const x = X(tt), y = this.y(p); if (y === null || x < -50 || x > w + 50) { on = false; continue } if (on) c.lineTo(x, y); else c.moveTo(x, y); on = true; ex = x; ey = y }
        c.stroke()
        if (ex) text(d.label, ex + 4, ey, { col: d.layer === 'volume' ? pal.accent : pal.warn, tries: [0, 14, -14, 28, -28], shiftX: [0, -60, -120], clear: true })
      } else if (d.kind === 'break') {
        const y = this.y(d.price!), x0 = X(d.t1!), x1 = X(d.t2!)
        if (y === null) continue
        line(x0, crisp(y), x1, crisp(y), col, [2, 2]); text(d.label, (x0 + x1) / 2, y - side * 10, { col, align: 'center', tries: [0, side * 20, -side * 14, side * 34, -side * 28], shiftX: [0, -50, 50, -100], clear: true })
      } else if (d.kind === 'line') {
        const y0 = this.y(d.p1!), y1 = this.y(d.p2!), x0 = X(d.t1!), x1 = X(d.t2!)
        if (y0 === null || y1 === null) continue
        line(x0, y0, x1, y1, col, [], 1.5); text(d.label, x0, y0 + side * 14, { col, tries: [0, -side * 28, side * 14, side * 28], shiftX: [0, 40, 90], clear: true })
      } else if (d.kind === 'sweep') {
        const x = X(d.t!), y = this.y(d.price!), tip = this.y(d.tip!)
        if (y === null || tip === null) continue
        line(x - 7 * k, crisp(y), x + 2 * k, crisp(y), pal.warn, [3, 3])
        c.strokeStyle = pal.warn; c.lineWidth = 1.5; c.beginPath(); c.arc(x, tip, 5, 0, 7); c.stroke()
        text(d.label, x, tip + side * 16, { col: pal.warn, align: 'center', tries: [0, side * 14, side * 28, side * 42], clear: true })
      } else if (d.kind === 'level') {
        const y = this.y(d.price!)
        if (y === null) continue
        line(X(d.t1!), crisp(y), X(d.t2!) + k * 3, crisp(y), pal.accent, [6, 3]); text(d.label, X(d.t1!), y - 9, { col: pal.accent, tries: [0, 18], shiftX: [0, 50, 100, 150, 200], clear: true })
      } else {
        const y = this.y(d.top!)
        if (y !== null) text(d.label, X(d.t1!) + 2, y - 8, { col: d.kind === 'zone' ? pal.accent : pal.warn, tries: [0, (this.y(d.bottom!) ?? y) - y + 17, -14, (this.y(d.bottom!) ?? y) - y + 31], shiftX: [0, -50, 50], clear: true })
      }
    }

    // signal labels: the selected one, then the newest. Older ones fade and give way.
    this.markerRects = []
    const ms = s.markers.filter((m) => { const x = X(m.t); return x > -10 && x < w + 10 }).sort((p, q) => +q.selected - +p.selected || q.t - p.t)
    for (const m of ms) {
      const i = Math.min(n - 1, Math.max(0, Math.floor(this.index(m.t) + 1e-6))), x = a + i * k, up = m.dir > 0
      const y = this.y(up ? this.lows[i] : this.highs[i])
      if (y === null) continue
      const sg = up ? 1 : -1, col = up ? pal.up : pal.down
      c.globalAlpha = m.selected ? 1 : m.faded ? .5 : .95
      const done = m.result === 'win' ? ' ✓' : m.result === 'loss' ? ' ✕' : ''
      const r = k < 1.2 && !m.selected ? null : text(`${up ? '▲ Buy' : '▼ Sell'} ${m.grade}${done}`, x, y + sg * 20, { col: '#fff', bg: col, bold: true, align: 'center', tries: [0, sg * 20, sg * 40, sg * 60, sg * 80] })
      c.fillStyle = col; c.beginPath(); c.moveTo(x, y + sg * 4); c.lineTo(x - 4, y + sg * 10); c.lineTo(x + 4, y + sg * 10); c.fill()
      this.markerRects.push({ id: m.id, r: r ?? { x: x - 8, y: y - 8 + sg * 7, w: 16, h: 16 } })
      c.globalAlpha = 1
    }

    // key levels: thin line, quiet name on the right
    for (const l of s.levels) {
      const y = this.y(l.price)
      if (y === null || y < 0 || y > h) continue
      const col = l.key === 'round' ? pal.text3 : pal.text2
      line(0, crisp(y), w, crisp(y), alpha(col, l.key === 'round' ? .28 : .5), l.key === 'round' ? [1, 4] : [6, 5])
      text(l.name, w - 6, y - 8, { col, align: 'right', tries: [0, 16], own: y, clear: true, shiftX: [0, -110] })
    }

    // session names sit on the bottom edge
    if (this.tfSec <= 3600) for (const q of s.sessions) {
      const x0 = X(q.a) - k / 2, x1 = X(q.b) - k / 2
      if (x1 < 0 || x0 > w || x1 - x0 < 62) continue
      text(SESSION[q.s], Math.max(x0, 0) + 5, h - 12, { col: `rgba(${SESSION_RGB[q.s]},1)`, size: 10, shiftX: [0, 46] })
    }

    for (const u of [...s.shapes, ...(s.draft ? [s.draft] : [])]) {
      const x0 = X(u.a.t), x1 = X(u.b.t), y0 = this.y(u.a.p), y1 = this.y(u.b.p)
      if (y0 === null || y1 === null) continue
      const sel = s.selected === u.id, col = pal.accent
      if (u.kind === 'line') line(x0, y0, x1, y1, col, [], sel ? 2.5 : 1.5)
      else if (u.kind === 'hline') { line(0, crisp(y0), w, crisp(y0), col, [], sel ? 2.5 : 1.5); text(u.a.p.toFixed(this.digits), 6, y0 - 9, { col, tries: [0, 18] }) }
      else {
        const up = u.b.p >= u.a.p, bc = u.kind === 'measure' ? (up ? pal.up : pal.down) : col
        c.fillStyle = alpha(bc, .12); c.fillRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0))
        c.strokeStyle = alpha(bc, .9); c.lineWidth = sel ? 2 : 1; c.strokeRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0))
        if (u.kind === 'measure') { const d = u.b.p - u.a.p, bars = Math.round(this.index(u.b.t) - this.index(u.a.t)); text(`${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(this.digits)} (${((d / u.a.p) * 100).toFixed(2)}%), ${Math.abs(bars)} candles`, (x0 + x1) / 2, Math.min(y0, y1) - 13, { col: '#fff', bg: bc, bold: true, align: 'center', tries: [0, Math.abs(y1 - y0) + 26] }) }
      }
      if (sel) for (const [px, py] of [[x0, y0], [x1, y1]]) { c.fillStyle = pal.bg; c.strokeStyle = col; c.lineWidth = 2; c.beginPath(); c.arc(px, py, 4, 0, 7); c.fill(); c.stroke() }
    }
    this.lastRects = used
  }
  lastRects: Rect[] = []

  /** Nearest saved drawing under the pointer. */
  shapeAt(x: number, y: number): string | null {
    for (const u of [...this.state.shapes].reverse()) {
      const x0 = this.x(u.a.t), x1 = this.x(u.b.t), y0 = this.y(u.a.p) ?? -99, y1 = this.y(u.b.p) ?? -99
      if (u.kind === 'hline') { if (Math.abs(y - y0) < 7) return u.id; continue }
      if (u.kind === 'line') { const L = Math.hypot(x1 - x0, y1 - y0) || 1, q = Math.max(0, Math.min(1, ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / L / L)); if (Math.hypot(x - x0 - q * (x1 - x0), y - y0 - q * (y1 - y0)) < 7) return u.id; continue }
      const inX = x > Math.min(x0, x1) - 6 && x < Math.max(x0, x1) + 6, inY = y > Math.min(y0, y1) - 6 && y < Math.max(y0, y1) + 6
      const edge = Math.min(Math.abs(x - x0), Math.abs(x - x1), Math.abs(y - y0), Math.abs(y - y1)) < 7
      if (inX && inY && edge) return u.id
    }
    return null
  }
}
