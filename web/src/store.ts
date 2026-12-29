import { create } from 'zustand'
import { get, api, type AppState, type Signal, type Sym, type TF, type Settings } from './api'
import { setTz } from './time'
import type { Tool } from './chart/core'

export type Layer = 'sessions' | 'levels' | 'signals' | 'averages' | 'vwap' | 'volume' | 'r_trend' | 'r_smart' | 'r_liquidity' | 'r_volume' | 'old'
export const LAYERS: { key: Layer; name: string; group: string }[] = [
  { key: 'signals', name: 'Signals', group: 'Chart' }, { key: 'levels', name: 'Key levels', group: 'Chart' }, { key: 'sessions', name: 'Sessions', group: 'Chart' },
  { key: 'averages', name: 'Moving averages (20, 50)', group: 'Chart' }, { key: 'vwap', name: 'VWAP', group: 'Chart' }, { key: 'volume', name: 'Tick volume', group: 'Chart' }, { key: 'old', name: 'All past signals', group: 'Chart' },
  { key: 'r_trend', name: 'Trend', group: 'Reasons for a signal' }, { key: 'r_smart', name: 'Smart money', group: 'Reasons for a signal' }, { key: 'r_liquidity', name: 'Liquidity', group: 'Reasons for a signal' }, { key: 'r_volume', name: 'Volume', group: 'Reasons for a signal' },
]
const DEF: Record<Layer, boolean> = { signals: true, levels: true, sessions: true, averages: false, vwap: false, volume: false, old: false, r_trend: true, r_smart: true, r_liquidity: true, r_volume: true }
const load = <T,>(k: string, d: T): T => { try { const v = localStorage.getItem('pl.' + k); return v ? { ...(d as any), ...JSON.parse(v) } : d } catch { return d } }
const val = (k: string, d: string) => localStorage.getItem('pl.' + k) || d

export type Tab = 'signals' | 'track' | 'journal' | 'backtest' | 'lessons' | 'panel'
export type Page = 'today' | 'chart' | 'signals' | 'replay' | 'journal' | 'more' | 'plan' | 'track' | 'backtest' | 'lessons' | 'panel' | 'settings' | 'demo' | 'alerts'
interface S {
  app: AppState | null; error: string | null; login: { configured?: boolean } | null
  sym: Sym; tf: TF; tool: Tool; layers: Record<Layer, boolean>; theme: 'dark' | 'light'
  page: Page; tab: Tab | null; side: boolean; panelH: number
  sel: Signal | null; selBusy: boolean; learn: string | null; tour: boolean; toast: string | null; journalFor: Signal | null; rev: number
  ticks: Partial<Record<Sym, { t: number; bid: number; ask: number }>>; online: boolean
  set: (p: Partial<S>) => void
  refresh: () => Promise<void>
  pick: (id: string | null, kind?: string, go?: boolean) => Promise<void>
  setSym: (s: Sym) => void; setTf: (t: TF) => void; toggle: (l: Layer) => void; setTheme: (t: 'dark' | 'light') => void; say: (m: string) => void
  saveSettings: (p: Partial<Settings>) => Promise<void>
}
const isMobile = () => innerWidth < 900 || (innerHeight < 480 && matchMedia('(pointer: coarse)').matches)
let toastT = 0
export const useApp = create<S>((set, g) => ({
  app: null, error: null, login: null, sym: val('sym', 'XAUUSD') as Sym, tf: val('tf', 'M30') as TF, tool: 'cross', layers: load('layers', DEF), theme: val('theme', 'dark') as 'dark',
  page: isMobile() ? 'today' : 'chart', tab: null, side: val('side', '1') === '1', panelH: Number(val('panelH', '320')), sel: null, selBusy: false, learn: null, tour: false, toast: null, journalFor: null, rev: 0, ticks: {}, online: true,
  set: (p) => set(p),
  refresh: async () => { try { const app = await get<AppState>('/state'); setTz(app.settings.tz); set({ app, error: null, online: true }) } catch (e: any) { set({ online: false, error: e.message }) } },
  pick: async (id, kind, go = true) => {
    if (!id) return set({ sel: null })
    set({ selBusy: true })
    try { const sel = await get<Signal>(`/signal/${encodeURIComponent(id)}`, { kind }); const p: Partial<S> = { sel, selBusy: false }; if (go) { p.page = 'chart'; if (sel.symbol !== g().sym) p.sym = sel.symbol; if (sel.tf !== g().tf) p.tf = sel.tf } set(p) }
    catch (e: any) { set({ selBusy: false }); g().say(e.message) }
  },
  setSym: (sym) => { localStorage.setItem('pl.sym', sym); set({ sym, sel: null }) },
  setTf: (tf) => { localStorage.setItem('pl.tf', tf); set({ tf }) },
  toggle: (l) => { const layers = { ...g().layers, [l]: !g().layers[l] }; localStorage.setItem('pl.layers', JSON.stringify(layers)); set({ layers }) },
  setTheme: (theme) => { localStorage.setItem('pl.theme', theme); document.documentElement.dataset.theme = theme; document.querySelector('meta[name=theme-color]')?.setAttribute('content', theme === 'dark' ? '#131722' : '#ffffff'); set({ theme }) },
  say: (toast) => { clearTimeout(toastT); set({ toast }); toastT = window.setTimeout(() => set({ toast: null }), 2600) },
  saveSettings: async (p) => { await api('/settings', p); await g().refresh(); set({ rev: g().rev + 1 }) },
}))
export const useMobile = () => { const [m, s] = useState(isMobile()); useEffect(() => { const f = () => s(isMobile()); addEventListener('resize', f); return () => removeEventListener('resize', f) }, []); return m }
import { useEffect, useState } from 'react'

/** Live messages from the server, with automatic reconnect. */
export function connect() {
  let ws: WebSocket, wait = 1000, dead = false
  const open = () => {
    ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`)
    ws.onopen = () => { wait = 1000; useApp.getState().refresh() }
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data), s = useApp.getState()
      if (m.type === 'tick') useApp.setState({ ticks: { ...s.ticks, [m.symbol]: m } })
      window.dispatchEvent(new CustomEvent('pl-live', { detail: m }))
      if (m.type === 'signal' || m.type === 'follow') { useApp.setState({ rev: s.rev + 1 }); s.say(m.type === 'signal' ? 'New signal' : 'Signal update') }
    }
    ws.onclose = () => { if (!dead) setTimeout(open, (wait = Math.min(wait * 1.7, 15000))) }
  }
  open()
  return () => { dead = true; ws.close() }
}
/** Small data hook: loading, error and reload in one place. */
export function useGet<T>(path: string | null, params: Record<string, unknown> = {}, deps: unknown[] = []) {
  const [st, set] = useState<{ data?: T; error?: string; busy: boolean }>({ busy: !!path })
  const [n, bump] = useState(0)
  useEffect(() => {
    if (!path) { set({ busy: false }); return }
    let on = true; set((s) => ({ ...s, busy: true, error: undefined }))
    get<T>(path, params).then((data) => on && set({ data, busy: false }), (e) => on && set((s) => ({ ...s, error: e.message, busy: false })))
    return () => { on = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, JSON.stringify(params), n, ...deps])
  return { ...st, reload: () => bump((x) => x + 1) }
}
