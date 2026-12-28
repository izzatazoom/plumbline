import type { TF } from './api'
let tz = 'Asia/Kuala_Lumpur'
const cache = new Map<string, Intl.DateTimeFormat>()
const fmt = (k: string, o: Intl.DateTimeFormatOptions) => { const id = tz + k; let f = cache.get(id); if (!f) { f = new Intl.DateTimeFormat('en-GB', { timeZone: tz, ...o }); cache.set(id, f) } return f }
export const setTz = (z: string) => { try { new Intl.DateTimeFormat('en-GB', { timeZone: z }); tz = z } catch { /* keep the old zone */ } }
const offs = new Map<number, number>()
/** Seconds to add to UTC for the chosen zone, cached per hour. */
export function offset(t: number) {
  if (tz === 'Asia/Kuala_Lumpur') return 28800
  const h = Math.floor(t / 3600); let o = offs.get(h)
  if (o === undefined) { const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: tz, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric' }).formatToParts(h * 3600000).map((x) => [x.type, +x.value])); o = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) / 1000 - h * 3600; offs.set(h, o) }
  return o
}
/** Chart time: local wall clock for intraday candles, broker date for daily and longer. */
export const toChart = (t: number, tf: TF) => (tf === 'D1' || tf === 'W1' || tf === 'MN' ? Math.floor((t + 10800) / 86400) * 86400 : t + offset(t))
export const clock = (t: number) => fmt('c', { hour: 'numeric', minute: '2-digit', hour12: true }).format(t * 1000).toUpperCase()
export const day = (t: number) => fmt('d', { day: 'numeric', month: 'short' }).format(t * 1000)
export const dayYear = (t: number) => fmt('dy', { day: 'numeric', month: 'short', year: 'numeric' }).format(t * 1000)
export const when = (t: number) => `${fmt('w', { weekday: 'short' }).format(t * 1000)} ${day(t)}, ${clock(t)}`
export const whenYear = (t: number) => `${dayYear(t)}, ${clock(t)}`
export const span = (s: number) => { s = Math.max(0, Math.round(s)); const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60); return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m` }
export const countdown = (s: number) => { s = Math.max(0, Math.floor(s)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60; const p = (n: number) => String(n).padStart(2, '0'); return h ? `${h}:${p(m)}:${p(x)}` : `${p(m)}:${p(x)}` }
export const price = (x: number | null | undefined, d = 2) => (x == null ? '–' : x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }))
export const rr = (x: number | null | undefined, d = 2) => (x == null ? '–' : `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(x).toFixed(d)}R`)
/** +0.12%, −0.12%, and plain 0.00% when it rounds to nothing. */
export const signed = (x: number) => { const v = Math.abs(x * 100).toFixed(2); return `${v === '0.00' ? '' : x > 0 ? '+' : '−'}${v}%` }
export const pct = (x: number | null | undefined, d = 0) => (x == null ? '–' : `${(x * 100).toFixed(d)}%`)
export const usd = (x: number, d = 2) => `$${x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`
