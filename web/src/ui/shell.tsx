import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Bell, BookOpen, BoxSelect, ChevronDown, CandlestickChart, Crosshair, Eraser, FlaskConical, History, Keyboard, Layers, List, Map as MapIcon, Menu, Minus, MoreHorizontal, NotebookPen, PanelBottom, PanelRight, Play, Ruler, Settings2, Slash, X } from 'lucide-react'
import { LAYERS, useApp, type Page, type Tab } from '../store'
import { TF_LABEL, TFS, type Sym, type TF } from '../api'
import type { Tool } from '../chart/core'
import { price, signed } from '../time'
import { MARKET, Modal, Switch, Unproven } from './bits'

const TF_NAME: Record<TF, string> = { M1: '1 minute', M5: '5 minutes', M15: '15 minutes', M30: '30 minutes', H1: '1 hour', H4: '4 hours', D1: '1 day', W1: '1 week', MN: '1 month' }
export function Pop({ label, icon, children, title, cls = 'icon' }: { label?: ReactNode; icon?: ReactNode; children: (close: () => void) => ReactNode; title: string; cls?: string }) {
  const [on, set] = useState(false), ref = useRef<HTMLDivElement>(null)
  useEffect(() => { if (!on) return; const f = (e: PointerEvent) => !ref.current?.contains(e.target as Node) && set(false), k = (e: KeyboardEvent) => e.key === 'Escape' && set(false); addEventListener('pointerdown', f); addEventListener('keydown', k); return () => { removeEventListener('pointerdown', f); removeEventListener('keydown', k) } }, [on])
  return <div className="pop" ref={ref}><button className={`${cls} ${on ? 'open' : ''}`} aria-expanded={on} aria-label={title} title={title} onClick={() => set(!on)}>{icon}{label}</button>{on && <div className="menu">{children(() => set(false))}</div>}</div>
}
export function LayerMenu() {
  const { layers, toggle } = useApp()
  return <>{['Chart', 'Reasons for a signal'].map((g) => <div key={g}><div className="menu-h">{g}</div>{LAYERS.filter((l) => l.group === g).map((l) => <Switch key={l.key} on={layers[l.key]} set={() => toggle(l.key)}>{l.name}</Switch>)}</div>)}</>
}
export function StatusDot() {
  const { app, online } = useApp(), st = app?.status
  if (!online) return <span className="status bad"><i />Not connected</span>
  if (!st) return null
  const m = { live: ['ok', 'Live'], playback: ['ok', 'Practice playback'], closed: ['', 'Market closed'], delayed: ['bad', 'Prices delayed'], disconnected: ['warn', 'No live prices'] }[st.state]
  return <span className={`status ${m[0]}`} title={st.label}><i />{m[1]}</span>
}
export const Markets = () => { const { sym, setSym } = useApp(); return <div className="seg mk" role="tablist" aria-label="Market">{(['XAUUSD', 'NAS100'] as Sym[]).map((s) => <button key={s} role="tab" aria-selected={s === sym} className={s === sym ? 'on' : ''} onClick={() => setSym(s)}>{MARKET[s]}</button>)}</div> }

export function TopBar() {
  const { tf, setTf, page, set, side, tab } = useApp()
  const go = (p: Page) => set({ page: page === p ? 'chart' : p })
  return <header className="topbar"><Markets /><span className="vr" />
    <div className="seg tfs" role="tablist" aria-label="Candle size">{TFS.map((t) => <button key={t} role="tab" aria-selected={t === tf} title={TF_NAME[t]} className={t === tf ? 'on' : ''} onClick={() => setTf(t)}>{TF_LABEL[t]}</button>)}</div><span className="vr" />
    <Pop title="Layers" cls="btn flat" icon={<Layers size={16} strokeWidth={1.75} />} label="Layers">{() => <LayerMenu />}</Pop>
    <button className={`btn flat ${page === 'replay' ? 'on' : ''}`} onClick={() => go('replay')}><Play size={15} strokeWidth={1.75} />Replay</button>
    <span className="grow" /><StatusDot />
    <button className="icon" title="Alerts" aria-label="Alerts" onClick={() => go('alerts')}><Bell size={17} strokeWidth={1.75} /></button><button className="icon" title="Demo test" aria-label="Demo test" onClick={() => go('demo')}><FlaskConical size={17} strokeWidth={1.75} /></button><button className="icon" title="Settings" aria-label="Settings" onClick={() => go('settings')}><Settings2 size={17} strokeWidth={1.75} /></button><span className="vr" />
    <button className={`icon ${tab ? 'on' : ''}`} title="Bottom panel (B)" aria-label="Bottom panel" onClick={() => set({ tab: tab ? null : 'signals' })}><PanelBottom size={17} strokeWidth={1.75} /></button>
    <button className={`icon ${side ? 'on' : ''}`} title="Sidebar (S)" aria-label="Sidebar" onClick={() => { localStorage.setItem('pl.side', side ? '0' : '1'); set({ side: !side }) }}><PanelRight size={17} strokeWidth={1.75} /></button>
  </header>
}
const TOOLS: [Tool, string, ReactNode][] = [['cross', 'Crosshair', <Crosshair size={18} strokeWidth={1.6} />], ['line', 'Trend line (T)', <Slash size={18} strokeWidth={1.6} />], ['hline', 'Horizontal line (H)', <Minus size={18} strokeWidth={1.6} />], ['box', 'Box (X)', <BoxSelect size={18} strokeWidth={1.6} />], ['measure', 'Measure (M)', <Ruler size={18} strokeWidth={1.6} />]]
export function ToolButtons() {
  const { tool, set, say } = useApp()
  return <>{TOOLS.map(([k, n, i]) => <button key={k} className={`icon ${tool === k ? 'on' : ''}`} aria-pressed={tool === k} aria-label={n.replace(/ \(.\)/, '')} title={n} onClick={() => set({ tool: k })}>{i}</button>)}<span className="hr tool-hr" /><button className="icon" aria-label="Clear drawings" title="Clear drawings" onClick={() => { if (confirm('Remove all your drawings on this market?')) { dispatchEvent(new Event('pl-clear')); say('Drawings cleared') } }}><Eraser size={18} strokeWidth={1.6} /></button></>
}
export const Tools = () => { const [h, set] = useState(false); return <nav className="toolrail" aria-label="Drawing tools"><ToolButtons /><span className="grow" /><button className="icon" title="Keyboard shortcuts (?)" aria-label="Keyboard shortcuts" onClick={() => set(true)}><Keyboard size={18} strokeWidth={1.6} /></button><Keys open={h} close={() => set(false)} /></nav> }
const KEYS: [string, string][] = [['1 to 9', 'Candle size, 1 minute to 1 month'], ['G / N', 'Gold / Nasdaq'], ['T, H, X, M', 'Trend line, horizontal line, box, measure'], ['Esc', 'Back to crosshair, or close'], ['Del', 'Delete the selected drawing'], ['B', 'Bottom panel'], ['S', 'Sidebar'], ['R', 'Replay'], ['Space / →', 'Replay: play or pause / next candle'], ['B, S, K', 'Replay answers: buy, sell, skip'], ['?', 'This list']]
export const Keys = ({ open, close }: { open: boolean; close: () => void }) => <Modal open={open} close={close} title="Keyboard shortcuts"><table><tbody>{KEYS.map(([k, n]) => <tr key={k}><td className="strong nowrap">{k}</td><td>{n}</td></tr>)}</tbody></table></Modal>

export function Watchlist() {
  const { app, sym, setSym, ticks } = useApp()
  if (!app) return null
  return <div className="watchlist">{(['XAUUSD', 'NAS100'] as Sym[]).map((s) => { const m = app.markets[s], px = ticks[s]?.bid ?? m.price, d = m.prev_close ? px / m.prev_close - 1 : 0
    return <button key={s} className={`wl ${s === sym ? 'on' : ''}`} onClick={() => setSym(s)}><span className="wl-n"><span className="strong">{MARKET[s]}</span></span><span className="num right">{price(px, m.spec.digits)}</span><span className={`num right wl-c ${d >= 0 ? 'up' : 'down'}`}>{signed(d)}</span></button> })}
    <div className="wl-foot small muted">{app.status.label}<Unproven proven={app.markets[sym].proven} /></div></div>
}
export const TABS: [Tab, string][] = [['signals', 'Signals'], ['panel', 'Strategy vote'], ['track', 'Track record'], ['journal', 'Journal'], ['backtest', 'Backtest'], ['lessons', 'Lessons']]
export function BottomBar({ children }: { children: ReactNode }) {
  const { tab, set, panelH } = useApp(), st = useRef({ y: 0, h: 0 })
  const h = Math.min(panelH, innerHeight - 260)
  return <section className={`bottom ${tab ? 'open' : ''}`} style={tab ? { height: h } : undefined}>
    {tab && <div className="resizer" role="separator" aria-label="Resize panel" onPointerDown={(e) => { st.current = { y: e.clientY, h }; e.currentTarget.setPointerCapture(e.pointerId) }} onPointerMove={(e) => { if (e.buttons) set({ panelH: Math.max(140, Math.min(innerHeight - 260, st.current.h + st.current.y - e.clientY)) }) }} onPointerUp={() => localStorage.setItem('pl.panelH', String(useApp.getState().panelH))} />}
    <div className="tabs" role="tablist">{TABS.map(([k, n]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => set({ tab: tab === k ? null : k })}>{n}</button>)}<span className="grow" />{tab && <button className="icon" aria-label="Close panel" onClick={() => set({ tab: null })}><X size={16} /></button>}</div>
    {tab && <div className="bottom-body">{children}</div>}
  </section>
}
const PH: [Page, string, ReactNode][] = [['chart', 'Chart', <CandlestickChart size={20} strokeWidth={1.7} />], ['signals', 'Signals', <List size={20} strokeWidth={1.7} />], ['replay', 'Replay', <History size={20} strokeWidth={1.7} />], ['journal', 'Journal', <NotebookPen size={20} strokeWidth={1.7} />], ['more', 'More', <Menu size={20} strokeWidth={1.7} />]]
export function PhoneTabs() {
  const { page, set } = useApp(), main = PH.some(([p]) => p === page) ? page : 'more'
  return <nav className="ptabs" aria-label="Main">{PH.map(([p, n, i]) => <button key={p} className={main === p ? 'on' : ''} aria-current={main === p ? 'page' : undefined} onClick={() => set({ page: p })}>{i}<span>{n}</span></button>)}</nav>
}
export function PhoneTop() {
  const { tf, setTf, sym, app, ticks } = useApp(), m = app?.markets[sym], px = ticks[sym]?.bid ?? m?.price, d = m?.prev_close && px ? px / m.prev_close - 1 : 0
  return <header className="ptop"><Markets /><span className="ptop-px num"><b>{price(px, m?.spec.digits)}</b><i className={d >= 0 ? 'up' : 'down'}>{signed(d)}</i></span><span className="grow" />
    <Pop title="Candle size" cls="btn flat" label={<>{TF_LABEL[tf]}<ChevronDown size={14} /></>}>{(close) => <div className="tf-grid">{TFS.map((t) => <button key={t} className={`btn flat ${t === tf ? 'on' : ''}`} onClick={() => { setTf(t); close() }}>{TF_NAME[t]}</button>)}</div>}</Pop>
    <Pop title="Layers and drawing" icon={<MoreHorizontal size={20} />}>{() => <><div className="menu-h">Draw</div><div className="row tool-row"><ToolButtons /></div><LayerMenu /></>}</Pop></header>
}
export { BookOpen, MapIcon }
