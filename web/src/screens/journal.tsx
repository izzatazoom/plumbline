import { useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { useApp, useGet } from '../store'
import { api, type Signal, type Sum, type Sym } from '../api'
import { day, pct, rr, usd, when } from '../time'
import { Dir, Empty, Fail, Loading, MARKET, Modal, StatLine } from '../ui/bits'
import { Pick } from './lists'

const MOODS = ['Calm', 'Confident', 'Unsure', 'Rushed', 'Frustrated', 'Tired']
export function LogTrade() {
  const s = useApp((x) => x.journalFor), close = () => useApp.setState({ journalFor: null })
  return <Modal open={!!s} close={close} title="Log a trade">{s && <Form key={s.id ?? 'new'} s={s.id ? s : null} close={close} />}</Modal>
}
function Form({ s, close }: { s: Signal | null; close: () => void }) {
  const { sym, say, rev } = useApp(), recent = useGet<Signal[]>(s ? null : '/signals', { symbol: sym, kind: 'live', limit: 12 })
  const [f, set] = useState<any>({ account: 'demo', symbol: s?.symbol ?? sym, dir: s?.dir ?? 1, lots: s ? String(s.size.lots) : '', entry: s ? s.entry.toFixed(2) : '', exit: '', pnl: '', mood: '', notes: '', signal_id: s?.id ?? '' }), [err, setErr] = useState('')
  const up = (k: string) => (e: any) => set({ ...f, [k]: e.target.value })
  const quick = (px: number) => set({ ...f, exit: px.toFixed(2) })
  const save = async () => { try { await api('/journal', { ...f, signal_id: f.signal_id || null, dir: Number(f.dir) }); useApp.setState({ rev: rev + 1 }); say('Trade saved'); close() } catch (e: any) { setErr(e.message) } }
  return <form className="stack g4" onSubmit={(e) => { e.preventDefault(); save() }}>
    <div className="row wrap g3"><Pick v={f.account} set={(account) => set({ ...f, account })} opts={[['demo', 'Demo'], ['real', 'Real']]} />{!s && <><Pick v={f.symbol as Sym} set={(symbol) => set({ ...f, symbol })} opts={[['XAUUSD', 'Gold'], ['NAS100', 'Nasdaq']]} /><Pick v={String(f.dir) as '1'} set={(dir) => set({ ...f, dir })} opts={[['1', 'Buy'], ['-1' as '1', 'Sell']]} /></>}</div>
    {s ? <p className="muted">{MARKET[s.symbol]} {s.dir > 0 ? 'buy' : 'sell'}, grade {s.grade}, {when(s.t)}</p> : <label className="field"><span>Which signal? (optional)</span><select className="input" value={f.signal_id} onChange={(e) => { const x = recent.data?.find((q) => q.id === e.target.value); set({ ...f, signal_id: e.target.value, ...(x ? { dir: x.dir, lots: String(x.size.lots), entry: x.entry.toFixed(2) } : {}) }) }}><option value="">My own idea</option>{recent.data?.map((x) => <option key={x.id} value={x.id}>{x.dir > 0 ? 'Buy' : 'Sell'} {x.grade}, {when(x.t)}</option>)}</select></label>}
    <div className="grid3"><label className="field"><span>Lots</span><input className="input" inputMode="decimal" value={f.lots} onChange={up('lots')} /></label><label className="field"><span>Entry price</span><input className="input" inputMode="decimal" value={f.entry} onChange={up('entry')} /></label><label className="field"><span>Exit price</span><input className="input" inputMode="decimal" value={f.exit} onChange={up('exit')} /></label></div>
    {s && <div className="row wrap"><span className="small muted">Exit at</span><button type="button" className="btn" onClick={() => quick(s.tp)}>Target</button><button type="button" className="btn" onClick={() => quick(s.stop)}>Stop loss</button><button type="button" className="btn" onClick={() => quick(s.entry)}>Breakeven</button></div>}
    <label className="field"><span>Profit or loss in $ (leave empty to work it out)</span><input className="input" inputMode="text" value={f.pnl} onChange={up('pnl')} /></label>
    <fieldset className="field plain"><span>How did you feel?</span><div className="row wrap">{MOODS.map((m) => <button type="button" key={m} aria-pressed={f.mood === m} className={`btn ${f.mood === m ? 'chosen' : ''}`} onClick={() => set({ ...f, mood: f.mood === m ? '' : m })}>{m}</button>)}</div></fieldset>
    <label className="field"><span>Notes</span><textarea className="input" value={f.notes} onChange={up('notes')} /></label>
    {err && <p className="down" role="alert">{err}</p>}<button className="btn primary big">Save trade</button>
  </form>
}
export function Journal() {
  const { rev, say } = useApp(), { data: d, error, busy, reload } = useGet<{ rows: any[]; summary: Sum; patterns: (Sum & { group: string; name: string; few: boolean })[]; compare: any; few: number; practice: { account: string; start: number; started: number; balance: number; trades: number; open: number; skipped: number; summary: Sum }[] }>('/journal', {}, [rev])
  const add = () => useApp.setState({ journalFor: {} as Signal })
  if (error) return <Fail msg={error} retry={reload} />
  if (busy && !d) return <Loading />
  return <div className="screen"><div className="screen-bar row between"><h2>Journal</h2><button className="btn primary" onClick={add}><Plus size={16} />Log a trade</button></div>
    {!!d?.practice.length && <div className="pad stack g2"><h3>Practice accounts</h3><table><tbody>{d.practice.map((p) => <tr key={p.account}><td>{p.account === 'noise' ? 'Noise area, Nasdaq' : 'Plumbline signals'} <span className="warn small">Unproven</span><div className="small muted">{p.trades} finished{p.trades ? `, average ${rr(p.summary.avg)}` : ''}, {p.open} open, {p.skipped} not taken</div></td><td className="right"><span className="strong">{usd(p.balance)}</span><div className="small muted">began at {usd(p.start, 0)}</div></td></tr>)}</tbody></table><p className="small muted">Both run by themselves, on paper, at live prices with all costs. They never send an order to MT5.</p></div>}
    {!d?.rows.length ? <Empty title="Your journal is empty">The practice accounts write their trades here by themselves. You can also log your own MT5 trades.</Empty> :
      <div className="scroll pad stack g5"><div className="cols">{d.summary.n > 0 && <section className="stack g1"><h3>Your own trades</h3><StatLine s={d.summary} /></section>}{d.compare && <section className="grow stack g1"><h3>You against the system, same {d.compare.n} signals</h3><table><tbody><tr><td>Your average</td><td className="right">{rr(d.compare.mine)}</td></tr><tr><td>System average</td><td className="right">{rr(d.compare.system)}</td></tr></tbody></table></section>}</div>
        {d.patterns.length > 0 && <section className="stack g1"><h3>Patterns</h3><table><thead><tr><th></th><th className="right">Trades</th><th className="right">Won</th><th className="right">Average</th></tr></thead><tbody>{d.patterns.map((p) => <tr key={p.group + p.name}><td><span className="muted">{p.group}: </span>{p.name}</td><td className="right">{p.n}</td><td className="right">{pct(p.win_rate)}</td><td className="right">{rr(p.avg)}</td></tr>)}</tbody></table>{d.patterns.some((p) => p.few) && <p className="notice">Most of these rest on fewer than {d.few} trades. Treat them as hints, not facts.</p>}</section>}
        <section className="stack g1"><h3>Trades</h3><table className="jr"><tbody>{d.rows.map((j) => <tr key={j.n}><td>{day(j.t)}<div className="small muted">{j.account === 'real' ? 'Real' : j.account === 'auto' ? 'Practice' : j.account === 'noise' ? 'Noise area' : 'Demo'}</div></td><td><span className="row">{MARKET[j.symbol as Sym]}<Dir d={j.dir} words={['Buy', 'Sell', '']} /></span><div className="small muted">{[j.grade && `Grade ${j.grade}`, j.lots && `${j.lots} lots`, j.mood, j.notes].filter(Boolean).join(', ')}</div></td><td className={`right strong ${(j.r ?? j.pnl ?? 0) >= 0 ? 'up' : 'down'}`}>{j.r != null ? rr(j.r) : j.account === 'auto' || j.account === 'noise' ? <span className="muted">{j.lots ? 'Open' : 'Not taken'}</span> : ''}<div className="small">{j.pnl != null ? usd(j.pnl) : ''}</div></td><td className="right">{j.account !== 'auto' && j.account !== 'noise' && <button className="icon" aria-label="Delete this journal entry" onClick={async () => { if (confirm('Delete this journal entry?')) { await api(`/journal/${j.n}`, undefined, 'DELETE'); say('Entry deleted'); reload() } }}><Trash2 size={15} /></button>}</td></tr>)}</tbody></table></section></div>}
  </div>
}
