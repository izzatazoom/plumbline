import { useEffect } from 'react'
import { ChevronRight } from 'lucide-react'
import { useApp, useGet } from '../store'
import type { Sym } from '../api'
import { clock, day, price, rr, signed, span, usd, when } from '../time'
import { Dir, Fail, Loading, MARKET } from '../ui/bits'

interface Account { key: string; name: string; about: string; start: number; balance: number; trades: number; open: number; skipped: number; line: [number, number][] }
interface Row { n: number; t: number; symbol: Sym; dir: number; account: string; lots: number | null; pnl: number | null; r: number | null }
interface Data { title: string; line: string; tone: 'live' | 'calm' | 'warn'; open: { id: string; t: number; symbol: Sym; dir: number; grade: string }[]; session: { name: string; open: boolean; start: number; end: number } | null; news: { t: number; name: string } | null; notes: string[]; recent: Row[]; now: number; accounts: Account[] }

/** Balance after each finished practice trade. The dashed line is where it began. */
function Balance({ a }: { a: Account }) {
  const v = a.line.map((p) => p[1]), lo = Math.min(...v), hi = Math.max(...v), y = (x: number) => 4 + 36 * (1 - (x - lo) / (hi - lo || 1)), x = (k: number) => 3 + (k / (v.length - 1)) * 294
  return <svg className="today-line" viewBox="0 0 300 44" preserveAspectRatio="none" role="img" aria-label={`Balance from ${usd(a.start, 0)} to ${usd(a.balance, 0)} over ${a.trades} trades`}><line x1={0} x2={300} y1={y(a.start)} y2={y(a.start)} stroke="var(--line-2)" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" /><path d={v.map((q, k) => `${k ? 'L' : 'M'}${x(k).toFixed(1)},${y(q).toFixed(1)}`).join('')} fill="none" stroke="var(--accent)" strokeWidth={1.75} strokeLinejoin="round" vectorEffect="non-scaling-stroke" /></svg>
}
const money = (x: number) => `${x > 0 ? '+' : x < 0 ? '−' : ''}${usd(Math.abs(x))}`

export function Today() {
  const { app, rev, ticks, set, setSym, pick } = useApp(), { data: d, error, busy, reload } = useGet<Data>('/today', {}, [rev])
  useEffect(() => { const i = setInterval(() => { if (!document.hidden) reload() }, 30000); return () => clearInterval(i) }, [reload])
  if (error && !d) return <Fail msg={error} retry={reload} />
  if (!d) return busy ? <Loading rows={6} /> : null
  const s = d.session
  return <div className="screen"><div className="scroll pad narrow stack g5 today">
    <section className={`today-top ${d.tone}`}><h1>{d.title}</h1><p>{d.line}</p>{d.open.map((x) => <button key={x.id} className="today-sig" onClick={() => pick(x.id, 'live')}><span className="strong">{MARKET[x.symbol]}</span><Dir d={x.dir} words={['Buy', 'Sell', '']} /><span className="muted grow">Grade {x.grade}, {clock(x.t)}</span><ChevronRight size={16} /></button>)}</section>
    {d.notes.map((n) => <p key={n} className="notice" role="alert">{n}</p>)}
    <div className="today-px">{(['XAUUSD', 'NAS100'] as Sym[]).map((k) => { const m = app?.markets[k], px = ticks[k]?.bid ?? m?.price, c = m?.prev_close && px ? px / m.prev_close - 1 : 0
      return <button key={k} onClick={() => { setSym(k); set({ page: 'chart' }) }}><span className="muted">{MARKET[k]}</span><b className="num">{price(px, m?.spec.digits)}</b><span className={`num ${c >= 0 ? 'up' : 'down'}`}>{signed(c)} today</span></button> })}</div>
    <section className="stack g3"><div className="row between"><h2>Practice money</h2><span className="tag warn">Unproven</span></div>{d.accounts.map((a) => { const g = a.balance - a.start; return <div key={a.key} className="today-acc"><div className="row between"><span className="strong">{a.name}</span><b className="num today-bal">{usd(a.balance)}</b></div><div className="row between small"><span className="muted">{a.about}</span><span className={`num ${g > 0 ? 'up' : g < 0 ? 'down' : 'muted'}`}>{a.trades ? money(g) : 'No trades yet'}</span></div>{a.trades > 0 && <><Balance a={a} /><p className="small muted">{a.trades} finished since {day(a.line[0][0])}{a.open ? `, ${a.open} open` : ''}{a.trades < 30 ? '. Too few to judge.' : ''}</p></>}{!a.trades && a.open > 0 && <p className="small muted">{a.open} open now</p>}</div> })}</section>
    <section className="stack g1"><div className="row between"><h2>Last practice trades</h2>{d.recent.length > 0 && <button className="linkish" onClick={() => set({ page: 'journal', tab: 'journal' })}>See all</button>}</div>{!d.recent.length ? <p className="muted">None yet. They appear here by themselves, win or lose.</p> : <table><tbody>{d.recent.map((j) => <tr key={j.n}><td><span className="row"><span className="strong">{MARKET[j.symbol]}</span><Dir d={j.dir} words={['Buy', 'Sell', '']} /></span><div className="small muted">{when(j.t)}{j.account === 'noise' ? ', noise area' : ''}</div></td><td className="right">{j.r != null ? <><span className={`strong num ${j.r >= 0 ? 'up' : 'down'}`}>{money(j.pnl ?? 0)}</span><div className="small muted">{rr(j.r)}</div></> : <span className="muted">{j.lots ? 'Open' : 'Not taken'}</span>}</td></tr>)}</tbody></table>}</section>
    <section className="stack g1"><h2>Coming up</h2><table><tbody>{s && <tr><td>{s.name} session</td><td className="right">{s.open ? `Open until ${clock(s.end)}` : `Opens in ${span(s.start - d.now)}`}</td></tr>}<tr><td>{d.news ? d.news.name : 'Big US news'}</td><td className="right">{d.news ? when(d.news.t) : 'None in 24 hours'}</td></tr></tbody></table></section>
  </div></div>
}
