import { useApp, useGet } from '../store'
import type { Sum } from '../api'
import { rr, when } from '../time'
import { Dir, Fail, Loading, MARKET, Vote } from '../ui/bits'

interface Row { key: string; name: string; by: string; rule: string; family: string; vote: number }
type Part = Sum & { range?: [number | null, number | null] }
interface Data { t: number; way: number; buy: number; sell: number; asked: number; families: Record<string, string>; rows: Row[]; recent: { t: number; way: number; buy: number; sell: number; day: number | null }[]; record: { trades: Record<'all' | 'buy' | 'sell', Part>; per_week: number } | null }
const edge = (p: Part) => { const [lo, hi] = p.range ?? [null, null]; return lo != null && lo > 0 ? 'Made money' : hi != null && hi < 0 ? 'Lost money' : 'No clear edge' }

export function PanelPage() {
  const { sym, rev } = useApp(), { data: d, error, busy, reload } = useGet<Data>('/panel', { symbol: sym }, [rev])
  if (error) return <Fail msg={error} retry={reload} />
  if (!d) return busy ? <Loading /> : null
  const none = d.asked - d.buy - d.sell, w = (n: number) => `${(100 * n) / Math.max(1, d.asked)}%`
  return <div className="screen"><div className="scroll pad stack g5">
    <div className="stack g2"><h2>{MARKET[sym]}: {d.way ? <span className={d.way > 0 ? 'up' : 'down'}>most say {d.way > 0 ? 'buy' : 'sell'}</span> : 'no majority'}</h2>
      <div className="vote-bar" role="img" aria-label={`${d.buy} buy, ${none} no view, ${d.sell} sell`}><i className="b" style={{ width: w(d.buy) }} /><i className="n" style={{ width: w(none) }} /><i className="s" style={{ width: w(d.sell) }} /></div>
      <p><strong className="up">{d.buy} buy</strong>, <strong className="down">{d.sell} sell</strong>, {none} no view. <span className="muted">Last closed candle, {when(d.t)}.</span></p>
      <p className="small muted">A majority needs two thirds of the strategies with a view, and at least half of them having one. Many of the trend rules think alike, so 10 trend votes are not 10 separate opinions.</p></div>
    {d.record && <section className="stack g1"><h3>Does following the majority work?</h3><table><thead><tr><th></th><th className="right">Trades</th><th className="right">Average</th></tr></thead><tbody>{(['buy', 'sell'] as const).map((k) => { const p = d.record!.trades[k]; return <tr key={k}><td>Most say {k}<div className="small warn">{edge(p)}</div></td><td className="right">{p.n}</td><td className="right">{rr(p.avg)}</td></tr> })}</tbody></table><p className="small muted">Each new majority since 2016, followed as a day trade after all costs. Use the vote as a second opinion, not a reason to trade.</p></section>}
    {Object.entries(d.families).map(([f, name]) => { const rows = d.rows.filter((r) => r.family === f); return <section key={f} className="stack g1"><h3>{name}</h3><table><tbody>{rows.map((r) => <tr key={r.key}><td>{r.name}<div className="small muted">{r.rule}. {r.by}.</div></td><td className="vote-cell"><Vote v={r.vote} /></td></tr>)}</tbody></table></section> })}
    <section className="stack g1"><h3>Latest majorities</h3>{!d.recent.length ? <p className="muted">None yet.</p> : <table><thead><tr><th>When</th><th>Said</th><th className="right">Price a day later</th></tr></thead><tbody>{d.recent.map((r) => <tr key={r.t}><td>{when(r.t)}<div className="small muted">{r.buy} buy, {r.sell} sell</div></td><td><Dir d={r.way} words={['Buy', 'Sell', '']} /></td><td className="right">{r.day == null ? <span className="muted">Not yet</span> : <span className={r.day * r.way >= 0 ? 'up' : 'down'}>{r.day >= 0 ? '+' : '−'}{Math.abs(r.day).toFixed(2)}%</span>}</td></tr>)}</tbody></table>}</section>
    <p className="small muted">These are published rules with their usual settings, not tuned. Funds keep their real strategies secret, so nobody can count those.</p>
  </div></div>
}
