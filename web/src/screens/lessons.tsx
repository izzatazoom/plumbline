import { useApp, useGet } from '../store'
import type { Sum } from '../api'
import { dayYear, rr, whenYear } from '../time'
import { Dir, Fail, Loading, MARKET } from '../ui/bits'

interface Pattern { name: string; state: 'idea' | 'watching' | 'nothing'; n: number; avg: number | null; other_n: number; other_avg: number | null; live_n: number; live_avg: number | null; live_other_n: number }
interface Review { id: string; kind: string; t: number; dir: number; grade: string; r: number | null; status: string; late: boolean; text: string }
interface Data { grades: Record<string, Sum>; past: number; since: number | null; live: number; open: number; patterns: Pattern[]; reviews: Review[]; need_live: number; elsewhere: { markets: { market: string; n: number; avg: number }[]; together: Sum; support: boolean } | null }
const WORD = { idea: 'Idea to check', watching: 'Watching', nothing: 'No clear difference' }

export function Lessons() {
  const { sym, rev, pick, sel } = useApp(), { data: d, error, busy, reload } = useGet<Data>('/lessons', { symbol: sym }, [rev])
  if (error) return <Fail msg={error} retry={reload} />
  if (!d) return busy ? <Loading /> : null
  const top = d.patterns.filter((p) => p.state !== 'nothing'), rest = d.patterns.filter((p) => p.state === 'nothing')
  const table = (rows: Pattern[]) => <table><thead><tr><th>Setups with this</th><th className="right">With it</th><th className="right">Without it</th><th className="right">Live so far</th></tr></thead><tbody>{rows.map((p) => <tr key={p.name}><td>{p.name}<div className={`small ${p.state === 'nothing' ? 'muted' : 'warn'}`}>{WORD[p.state]}</div></td><td className="right">{rr(p.avg)}<div className="small muted">{p.n} trades</div></td><td className="right">{rr(p.other_avg)}<div className="small muted">{p.other_n} trades</div></td><td className="right">{rr(p.live_avg)}<div className="small muted">{p.live_n} of {d.need_live}</div></td></tr>)}</tbody></table>
  return <div className="screen"><div className="scroll pad stack g5">
    <div className="stack g2"><h2>{MARKET[sym]}: lessons</h2><p className="muted">{d.past} past setups{d.since ? ` since ${dayYear(d.since)}` : ''}, and {d.live} finished live ones{d.open ? ` (${d.open} still open)` : ''}. A pattern in old data can be luck, so it only becomes an idea after {d.need_live} live setups with it and {d.need_live} without it agree. Nothing changes the strategy without your OK.</p></div>
    <section className="stack g1"><h3>How often each grade appears</h3><table><thead><tr><th></th><th className="right">Past setups</th><th className="right">Average</th></tr></thead><tbody>{(['A+', 'A', 'B'] as const).map((g) => <tr key={g}><td>Grade {g}</td><td className="right">{d.grades[g].n}</td><td className="right">{d.grades[g].n ? rr(d.grades[g].avg) : '–'}</td></tr>)}</tbody></table>{!d.grades['A+'].n && <p className="small muted">No past setup ever reached A+. Do not wait for one, and do not treat a B as more than a B.</p>}</section>
    {d.elsewhere && <section className="stack g1"><h3>The same strategy on markets it had never seen</h3><table><tbody>{d.elsewhere.markets.map((m) => <tr key={m.market}><td>{m.market}</td><td className="right">{m.n} trades</td><td className="right">{rr(m.avg)}</td></tr>)}</tbody></table><p className={`small ${d.elsewhere.support ? 'muted' : 'warn'}`}>{d.elsewhere.support ? 'It held up there too. That is support, not proof.' : 'It did not hold up there, so the past profit here may be luck.'}</p></section>}
    <section className="stack g2"><h3>Worth watching</h3>{top.length ? table(top) : <p className="muted">Nothing stands out from luck.</p>}</section>
    <section className="stack g2"><h3>Every finished live setup</h3>{!d.reviews.length ? <p className="muted">None yet. Each one is explained here when it ends, win or lose.</p> : d.reviews.map((r) => <button key={r.id} className={`li ${sel?.id === r.id ? 'on' : ''}`} onClick={() => pick(r.id, r.kind)}><span className="grow"><span className="strong"><Dir d={r.dir} words={['Buy', 'Sell', '']} /> {r.grade}, {whenYear(r.t)}</span><span className="small muted block">{r.text}{r.late ? ' Found after a restart, so no alert was sent.' : ''}</span></span><span className={r.r == null ? 'dim' : r.r >= 0 ? 'up' : 'down'}>{r.r == null ? 'Skipped' : rr(r.r)}</span></button>)}</section>
    <details><summary>Everything else that was compared</summary>{table(rest)}</details>
  </div></div>
}
