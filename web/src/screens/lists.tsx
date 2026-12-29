import { useState } from 'react'
import { useApp, useGet } from '../store'
import type { Signal, Sum, Sym } from '../api'
import { dayYear, pct, price, rr, when, whenYear } from '../time'
import { Dir, Empty, Equity, Fail, few, Learn, Loading, MARKET, Result, StatLine, Unproven } from '../ui/bits'

export const Pick = <T extends string>({ v, set, opts }: { v: T; set: (v: T) => void; opts: [T, string][] }) => <div className="seg" role="tablist">{opts.map(([k, n]) => <button key={k} role="tab" aria-selected={v === k} className={v === k ? 'on' : ''} onClick={() => set(k)}>{n}</button>)}</div>
type Kind = 'live' | 'backtest'

export function Signals() {
  const { sym, pick, sel, rev, app } = useApp(), practice = app?.status.kind === 'practice'
  const [kind, setKind] = useState<Kind>('backtest'), [gr, setGr] = useState<'all' | 'top'>('all')
  const { data, error, busy, reload } = useGet<Signal[]>('/signals', { symbol: sym, kind: kind === 'live' && practice ? 'practice' : kind, limit: 400, unseen: kind === 'backtest' ? 1 : undefined }, [rev])
  const rows = (data ?? []).filter((s) => gr === 'all' || s.grade !== 'B'), dg = app?.markets[sym].spec.digits ?? 2
  return <div className="screen"><div className="screen-bar row wrap g3"><Pick v={kind} set={setKind} opts={[['live', practice ? 'Practice playback' : 'Live'], ['backtest', 'Backtest']]} /><Pick v={gr} set={setGr} opts={[['all', 'All grades'], ['top', 'A and A+']]} /><span className="grow" />{kind === 'backtest' && <span className="small muted">From the locked test the tuning never saw</span>}</div>
    {error ? <Fail msg={error} retry={reload} /> : busy && !data ? <Loading rows={8} /> : !rows.length ? <Empty title={kind === 'live' ? 'No live signals yet' : 'No signals to show'}>{kind === 'live' ? 'They appear here when MT5 is open and a candle closes with enough agreement.' : 'Try showing all grades.'}</Empty> :
      <div className="list scroll" role="list">{rows.map((s) => <button key={s.id} role="listitem" className={`li sig ${sel?.id === s.id ? 'on' : ''}`} onClick={() => pick(s.id, s.kind)}>
        <span className="li-dir"><Dir d={s.dir} words={['Buy', 'Sell', '']} /></span><span className="strong li-gr">{s.grade}</span><span className="li-when">{whenYear(s.t)}</span><span className="li-px muted">{price(s.entry, dg)}</span><span className="li-fit small dim">{s.size.fits ? '' : 'Demo only'}</span><span className="li-res"><Result s={s} /></span></button>)}</div>}
  </div>
}
interface TrackData { summary: Sum; counts: Record<string, number>; equity: [number, number][]; by_grade: (Sum & { name: string })[]; by_session: (Sum & { name: string })[]; since: number | null; until: number | null }
export const By = ({ title, rows, learn }: { title: string; rows: (Sum & { name: string })[]; learn?: string }) => (!rows.length ? null : <section className="stack g1"><h3>{title}{learn && <Learn k={learn} />}</h3><table><thead><tr><th></th><th className="right">Trades</th><th className="right">Won</th><th className="right">Average</th></tr></thead><tbody>{rows.filter((r) => r.n).map((r) => <tr key={r.name}><td>{r.name}{r.n < 30 && <span className="dim small"> (few)</span>}</td><td className="right">{r.n}</td><td className="right">{pct(r.win_rate)}</td><td className={`right ${(r.avg ?? 0) >= 0 ? 'up' : 'down'}`}>{rr(r.avg)}</td></tr>)}</tbody></table></section>)
export function Track() {
  const { sym, rev, app } = useApp(), [k, set] = useState<'backtest' | 'live' | 'journal-auto' | 'journal-noise' | 'journal-demo' | 'journal-real'>('backtest')
  const { data: d, error, busy, reload } = useGet<TrackData>('/track', { kind: k, symbol: sym }, [rev])
  const about = { backtest: 'What the frozen strategy would have done on the locked test data.', live: 'Every live signal, whether or not you took it.', 'journal-auto': 'Trades the practice account took by itself, on paper, with live prices and all costs.', 'journal-noise': 'A separate test of one published rule on Nasdaq, on paper. It is unproven and never touches your signals.', 'journal-demo': 'Trades you logged from your demo account.', 'journal-real': 'Trades you logged from a real account.' }[k]
  return <div className="screen"><div className="screen-bar row wrap g3"><Pick v={k} set={set} opts={[['backtest', 'Backtest'], ['live', 'Live signals'], ['journal-auto', 'Practice account'], ['journal-noise', 'Noise area'], ['journal-demo', 'My demo'], ['journal-real', 'My real']]} /><span className="grow" /><Unproven proven={app?.markets[sym].proven} /></div>
    <div className="scroll pad stack g5">{error ? <Fail msg={error} retry={reload} /> : busy && !d ? <Loading /> : !d?.summary.n ? <Empty title="Nothing finished yet">{about}</Empty> : <>
      <div className="stack g1"><h2>{MARKET[sym]}: {k === 'backtest' ? 'backtest' : k === 'live' ? 'live signals' : k === 'journal-auto' ? 'practice account' : k === 'journal-noise' ? 'noise area' : 'my trades'}</h2><p className="muted">{about} {d.since && `${dayYear(d.since)} to ${dayYear(d.until!)}.`}{few(d.summary.n)}</p></div>
      <div className="cols"><StatLine s={d.summary} /><div className="grow"><Equity pts={d.equity} /></div></div>
      <p className="muted">{d.counts.win} wins, {d.counts.loss} losses, {d.counts.breakeven} breakeven, {d.counts.expired} skipped as too late{d.counts.open ? `, ${d.counts.open} still open` : ''}. Losing signals are never removed.</p>
      <div className="cols two"><By title="By grade" learn="grade" rows={d.by_grade} /><By title="By session" learn="sessions" rows={d.by_session} /></div></>}</div>
  </div>
}
const RULE_OK = ({ ok }: { ok: boolean }) => <span className={ok ? 'up strong' : 'down strong'}>{ok ? 'Yes' : 'No'}</span>
export function Backtest() {
  const { sym } = useApp(), { data, error, busy, reload } = useGet<any>('/backtest'), r = data?.markets?.[sym]
  if (error) return <Fail msg={error} retry={reload} />
  if (busy && !data) return <Loading />
  if (!r) return <Empty title="No backtest yet">Double-click backtest.bat on your laptop. It takes a few minutes and writes the report by itself.</Empty>
  const m: Sum = r.main, v: string = r.verdict, g = Object.entries(r.by_group) as [string, any][], NM: Record<string, string> = { trend: 'Trend', momentum: 'Momentum', smart: 'Smart money', liquidity: 'Liquidity', volume: 'Volume', related: 'Related markets' }
  return <div className="screen"><div className="scroll pad stack g5">
    <div className="stack g2"><div className="row g3 wrap"><h1>{MARKET[sym as Sym]}: <span className={v === 'Passed' ? 'up' : v === 'Weak' ? 'warn' : 'down'}>{v}</span></h1><span className="tag">{data.label}</span></div>
      <p className="lede">{v === 'Passed' ? 'It made money after costs on data it had never seen, and passed every check.' : v === 'Weak' ? 'It made money on unseen data, but not convincingly enough to trust.' : 'It did not pass on data it had never seen. Use the signals to practise, not with real money.'}</p></div>
    <div className="cols"><StatLine s={m} /><div className="grow stack g1"><h3>Did it pass each check?</h3><table><tbody>{data.rules.map((x: any) => <tr key={x.key}><td>{x.name}<div className="small muted">{x.text}</div></td><td className="right"><RULE_OK ok={r.checks[x.key]} /></td></tr>)}</tbody></table></div></div>
    <div className="cols two"><section className="stack g1"><h3>Compared with</h3><table><tbody><tr><td>Random entries, same stops and targets</td><td className="right">{rr(r.random.avg)}</td></tr><tr><td>Worse costs (1.5x spread, 2x slippage)</td><td className="right">{rr(r.worse.avg)}</td></tr><tr><td>A cheaper broker (comparison only)</td><td className="right">{rr(r.cheap.avg)}</td></tr></tbody></table></section>
      <section className="stack g1"><h3>How bad could it get?</h3><table><tbody><tr><td>Losing streak: typical / bad case</td><td className="right">{r.risk.streak_typical} / {r.risk.streak_bad}</td></tr><tr><td>Drop from peak: typical / bad case</td><td className="right">{r.risk.dd_typical}R / {r.risk.dd_bad}R</td></tr></tbody></table></section></div>
    <section className="stack g1"><h3>Did each group help? <Learn k="watching" /></h3><table><thead><tr><th></th><th>Role</th><th className="right">When it agreed</th><th className="right">When it did not</th></tr></thead><tbody>{g.map(([k, x]) => <tr key={k}><td>{NM[k]}</td><td className="muted">{x.counted ? 'Counts' : 'Watching only'}</td><td className="right">{x.agreed.n ? `${rr(x.agreed.avg)} (${x.agreed.n})` : '–'}</td><td className="right">{x.did_not.n ? `${rr(x.did_not.avg)} (${x.did_not.n})` : '–'}</td></tr>)}</tbody></table></section>
    <section className="stack g1"><h3>Would it fit a $100 account?</h3><p>{r.fit.could_take} of {r.fit.signals} signals fit 1% risk with $100. The typical smallest trade risked {`$${r.fit.typical_risk?.toFixed(2)}`}. To take half of them you would need about ${Math.round(r.fit.need50).toLocaleString('en-US')}, and ${Math.round(r.fit.need80).toLocaleString('en-US')} for 80%.</p>{!r.fit.verified && <p className="small muted">{r.fit.note}</p>}</section>
    <a className="btn" href="/api/report" target="_blank" rel="noreferrer">Open the full report</a>
  </div></div>
}
export { when }
