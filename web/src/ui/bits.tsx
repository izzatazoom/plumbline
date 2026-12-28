import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowDown, ArrowUp, Check, Copy, HelpCircle, Minus, X, CircleSlash2 } from 'lucide-react'
import { useApp } from '../store'
import type { Signal, Sum, Sym } from '../api'
import { LEARN } from './learn'
import { pct, rr } from '../time'

export const Learn = ({ k, label }: { k: string; label?: string }) => (LEARN[k] ? <button className="learn" onClick={(e) => { e.stopPropagation(); useApp.setState({ learn: k }) }} aria-label={`Learn: ${label ?? LEARN[k].title}`} title="Learn"><HelpCircle size={14} strokeWidth={1.75} /></button> : null)
export const Dir = ({ d, words = ['Up', 'Down', 'Mixed'] }: { d: number; words?: [string, string, string] | string[] }) => (
  <span className={`row dir ${d > 0 ? 'up' : d < 0 ? 'down' : 'muted'}`}>{d > 0 ? <ArrowUp size={13} strokeWidth={2.25} /> : d < 0 ? <ArrowDown size={13} strokeWidth={2.25} /> : <Minus size={13} />}{words[d > 0 ? 0 : d < 0 ? 1 : 2]}</span>)
export const Vote = ({ v }: { v: number }) => (v === 9 ? <span className="row dir dim"><CircleSlash2 size={13} />No data</span> : <Dir d={v} words={['Buy', 'Sell', 'Neutral']} />)
export const Unproven = ({ proven }: { proven?: boolean }) => (proven ? null : <button className="tag warn" onClick={(e) => { e.stopPropagation(); useApp.setState({ learn: 'unproven' }) }}>Unproven</button>)
export const Result = ({ s }: { s: Pick<Signal, 'result' | 'r'> }) => {
  const m = { win: ['up', 'Win'], loss: ['down', 'Loss'], breakeven: ['muted', 'Even'], expired: ['dim', 'Skipped'], open: ['muted', 'Open'] }[s.result] ?? ['dim', s.result]
  return <span className={m[0]}>{m[1]}{s.r != null && s.result !== 'expired' && s.result !== 'open' ? ` ${rr(s.r)}` : ''}</span>
}
export function CopyBtn({ text, label }: { text: string; label: string }) {
  const [ok, set] = useState(false)
  return <button className={`copy ${ok ? 'ok' : ''}`} aria-label={`Copy ${label}`} onClick={async () => {
    try { await navigator.clipboard.writeText(text) } catch { const t = document.createElement('textarea'); t.value = text; document.body.append(t); t.select(); document.execCommand('copy'); t.remove() }
    set(true); setTimeout(() => set(false), 1200)
  }}>{ok ? <Check size={15} /> : <Copy size={15} strokeWidth={1.75} />}<span>{ok ? 'Copied' : 'Copy'}</span></button>
}
export const Switch = ({ on, set, children }: { on: boolean; set: () => void; children: ReactNode }) => <button className="switch" role="switch" aria-checked={on} onClick={set}><span>{children}</span><i /></button>
export const Empty = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => <div className="empty"><strong>{title}</strong>{children && <p>{children}</p>}{action}</div>
export const Loading = ({ rows = 4 }: { rows?: number }) => <div className="stack g3 pad" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <div key={i} className="skel" style={{ height: 16, width: `${92 - ((i * 17) % 40)}%` }} />)}</div>
export const Fail = ({ msg, retry }: { msg: string; retry?: () => void }) => <Empty title="That did not load" action={retry && <button className="btn" onClick={retry}>Try again</button>}>{msg}</Empty>

/** Bottom sheet for phones: half and full height, drag to move, drag down to close. */
export function Sheet({ open, close, title, children, tall }: { open: boolean; close: () => void; title?: ReactNode; children: ReactNode; tall?: boolean }) {
  const [full, setFull] = useState(!!tall), ref = useRef<HTMLDivElement>(null), st = useRef({ y: 0, d: 0, on: false })
  useEffect(() => { if (open) setFull(!!tall) }, [open, tall])
  useEffect(() => { const f = (e: KeyboardEvent) => e.key === 'Escape' && close(); if (open) addEventListener('keydown', f); return () => removeEventListener('keydown', f) }, [open, close])
  if (!open) return null
  const mv = (y: number) => { if (ref.current) ref.current.style.transform = y > 0 ? `translateY(${y}px)` : '' }
  return <>
    {full && <div className="scrim" onClick={close} />}
    <div ref={ref} className={`sheet ${full ? 'full' : ''}`} role="dialog" aria-label={typeof title === 'string' ? title : 'Details'}>
      <div className="grab" onPointerDown={(e) => { st.current = { y: e.clientY, d: 0, on: true }; e.currentTarget.setPointerCapture(e.pointerId) }} onPointerMove={(e) => { if (!st.current.on) return; st.current.d = e.clientY - st.current.y; mv(st.current.d) }}
        onPointerCancel={() => { st.current.on = false; mv(0) }} onPointerUp={() => { const d = st.current.d; st.current.on = false; mv(0); if (d < -30) setFull(true); else if (d > 60) { if (full) setFull(false); else { const el = ref.current; if (el) { el.style.transition = 'transform 150ms ease-in'; el.style.transform = 'translateY(100%)' } setTimeout(close, 150) } } else if (Math.abs(d) < 5) setFull(!full) }}><i /></div>
      <div className="sheet-head"><div className="grow">{title}</div><button className="icon" onClick={close} aria-label="Close"><X size={18} /></button></div>
      <div className="sheet-body scroll">{children}</div>
    </div>
  </>
}
export function Modal({ open, close, title, children, wide }: { open: boolean; close: () => void; title: string; children: ReactNode; wide?: boolean }) {
  useEffect(() => { const f = (e: KeyboardEvent) => e.key === 'Escape' && close(); if (open) addEventListener('keydown', f); return () => removeEventListener('keydown', f) }, [open, close])
  if (!open) return null
  return <div className="modal-wrap" onPointerDown={(e) => e.target === e.currentTarget && close()}><div className={`modal ${wide ? 'wide' : ''}`} role="dialog" aria-label={title}><header className="row between"><h2>{title}</h2><button className="icon" onClick={close} aria-label="Close"><X size={18} /></button></header><div className="scroll modal-body">{children}</div></div></div>
}
export function LearnCard() {
  const k = useApp((s) => s.learn), close = () => useApp.setState({ learn: null }), l = k ? LEARN[k] : null
  return <Modal open={!!l} close={close} title={l?.title ?? ''}><div className="stack g3 prose">{l?.body.map((p) => <p key={p}>{p}</p>)}{l?.look && <p><strong>What to look for: </strong>{l.look}</p>}</div></Modal>
}
export const MARKET: Record<Sym, string> = { XAUUSD: 'Gold', NAS100: 'Nasdaq' }
export const few = (n: number, need = 30) => (n < need ? <span className="warn small"> (too few to trust)</span> : null)
export function StatLine({ s }: { s: Sum }) {
  if (!s.n) return <p className="muted">No finished trades yet.</p>
  return <dl className="stats">
    <div className="lead"><dt>Average per trade <Learn k="r" /></dt><dd className={(s.avg ?? 0) >= 0 ? 'up' : 'down'}>{rr(s.avg)}</dd></div>
    <div><dt>Trades</dt><dd>{s.n}</dd></div><div><dt>Win rate</dt><dd>{pct(s.win_rate)}</dd></div>
    <div><dt>Average win / loss</dt><dd>{rr(s.avg_win)} / {rr(s.avg_loss)}</dd></div>
    <div><dt>Profit factor <Learn k="pf" /></dt><dd>{s.pf?.toFixed(2) ?? '–'}</dd></div>
    <div><dt>Worst drop <Learn k="drawdown" /></dt><dd>{s.max_dd != null ? `${s.max_dd.toFixed(1)}R` : '–'}</dd></div>
    <div><dt>Longest losing streak</dt><dd>{s.streak}</dd></div>
  </dl>
}
/** Running total in R, with a hover readout. */
export function Equity({ pts, h = 150 }: { pts: [number, number][]; h?: number }) {
  const ref = useRef<HTMLDivElement>(null), [w, setW] = useState(600), [i, setI] = useState<number | null>(null)
  useEffect(() => { const r = new ResizeObserver(([e]) => setW(e.contentRect.width)); if (ref.current) r.observe(ref.current); return () => r.disconnect() }, [])
  if (pts.length < 2) return null
  const v = pts.map((p) => p[1]), lo = Math.min(0, ...v), hi = Math.max(0, ...v), y = (x: number) => 8 + (h - 24) * (1 - (x - lo) / (hi - lo || 1)), x = (k: number) => (k / (pts.length - 1)) * (w - 46)
  const d = pts.map((p, k) => `${k ? 'L' : 'M'}${x(k).toFixed(1)},${y(p[1]).toFixed(1)}`).join(''), last = v[v.length - 1], k = i ?? pts.length - 1
  return <div ref={ref} className="equity" onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); setI(Math.max(0, Math.min(pts.length - 1, Math.round(((e.clientX - r.left) / (w - 46)) * (pts.length - 1))))) }} onPointerLeave={() => setI(null)}>
    <svg width={w} height={h} role="img" aria-label={`Running total ${rr(last)} after ${pts.length} trades`}>
      <line x1={0} x2={w - 46} y1={y(0)} y2={y(0)} stroke="var(--line-2)" strokeDasharray="3 3" /><text x={w - 42} y={y(0) + 4} className="axis">0R</text>
      <path d={d} fill="none" stroke="var(--accent)" strokeWidth={1.75} strokeLinejoin="round" />
      <circle cx={x(k)} cy={y(v[k])} r={3.5} fill="var(--accent)" />{Math.abs(y(v[k]) - y(0)) > 12 && <text x={w - 42} y={y(v[k]) + 4} className="axis on">{rr(v[k], 1)}</text>}
    </svg>
    <p className="small muted">{i === null ? 'Running total of all results, oldest to newest' : `After trade ${k + 1}: ${rr(v[k], 1)}, ${new Date(pts[k][0] * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}`}</p>
  </div>
}
