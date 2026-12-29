import { useState, useEffect } from 'react'
import { ChevronDown, ChevronRight, NotebookPen } from 'lucide-react'
import { useApp } from '../store'
import type { Explain, Now, Signal } from '../api'
import { clock, day, pct, price, rr, span, usd, when, whenYear } from '../time'
import { CopyBtn, Dir, Empty, few, Learn, Loading, MARKET, Result, Unproven, Vote } from './bits'

const word = (s: Signal) => (s.dir > 0 ? 'Buy' : 'Sell')

/** The three lines you must be able to read in three seconds. */
export function Verdict({ s }: { s: Signal }) {
  const live = s.result === 'open', now = useApp((x) => x.app?.status.now ?? 0), late = live && (now > s.expires)
  const next = !live ? `Closed ${when(s.exit_t)}` : late ? 'Too late, skip this one' : `Enter in MT5 before ${clock(s.expires)}`
  return <div className={`verdict ${s.dir > 0 ? 'buy' : 'sell'} ${live && !late ? '' : 'past'}`}>
    <div className="row between"><Dir d={s.dir} words={['Buy', 'Sell', '']} /><span className="grade">Grade {s.grade}<Learn k="grade" /></span></div>
    <div className="row between"><span className="small next">{next}</span>{!live && <span className="strong num"><Result s={s} /></span>}</div>
  </div>
}
export function Ticket({ s }: { s: Signal }) {
  const d = useApp((x) => x.app?.markets[s.symbol].spec.digits ?? 2), bal = useApp((x) => x.app?.settings.balance ?? 100), z = s.size
  const Row = ({ k, v, copy, note }: { k: string; v: string; copy?: string; note?: string }) => <div className="trow"><span className="muted">{k}</span><span className="num strong">{v}</span>{copy !== undefined ? <CopyBtn text={copy} label={k} /> : <span className="dim small right">{note}</span>}</div>
  return <div className="ticket">
    {!z.fits && <p className="notice"><strong>Demo only: too big for your account.</strong> The smallest lot risks {usd(z.risk_usd)} ({z.risk_pct}%). You would need about ${z.need_balance.toLocaleString('en-US')} to risk 1%.</p>}
    <Row k="Lot size" v={String(z.lots)} copy={String(z.lots)} />
    <Row k="Entry" v={price(s.entry, d)} note="around" />
    <Row k="Stop loss" v={price(s.stop, d)} copy={s.stop.toFixed(d)} />
    <Row k="Take profit" v={price(s.tp, d)} copy={s.tp.toFixed(d)} />
    {!s.single && <Row k="Target 1" v={price(s.t1, d)} copy={s.t1.toFixed(d)} />}
    <Row k="Risk" v={`${usd(z.risk_usd)} (${z.risk_pct}%)`} note={`of ${usd(bal, 0)}`} />
    <p className="small muted">Skip if price is {s.dir > 0 ? 'above' : 'below'} {price(s.limit, d)}. Close it by {clock(s.flat)} if neither level is hit.</p>
    {!z.verified && <p className="small dim">Lot size uses assumed broker rules until MT5 is connected.</p>}
  </div>
}
export function Steps({ s }: { s: Signal }) {
  const d = useApp((x) => x.app?.markets[s.symbol].spec.digits ?? 2)
  return <ol className="steps">
    <li>In MT5, open {MARKET[s.symbol]} and tap Trade.</li><li>Set volume to {s.size.lots}.</li><li>Paste the stop loss and take profit.</li><li>Tap {s.dir > 0 ? 'Buy' : 'Sell'} by Market.</li>
    {s.single ? <li>Leave it alone. It closes at the target or the stop.</li> : <><li>At {price(s.t1, d)}, close {s.size.half_lots} lots. Then change the stop loss to {price(s.entry, d)}. The rest is now protected. <Learn k="protected" /></li><li>The rest closes at {price(s.t2, d)} or back at your entry.</li></>}
  </ol>
}
export function Groups({ e, dir }: { e: Explain; dir: number }) {
  const [open, set] = useState<string | null>(null)
  return <div className="groups">{e.groups.map((g) => { const top = g.methods.find((m) => m.vote === g.vote) ?? g.methods[0], on = open === g.key
    return <div key={g.key} className={`group ${g.counted ? '' : 'watch'} ${g.vote !== 9 && g.vote === -dir ? 'against' : ''}`}>
      <button className="group-row" aria-expanded={on} onClick={() => set(on ? null : g.key)}>{on ? <ChevronDown size={14} /> : <ChevronRight size={14} />}<span className="g-name">{g.name}{!g.counted && <span className="tag">Watching only</span>}</span><Vote v={g.vote} /></button>
      <p className="g-why small muted">{top?.text}<Learn k={g.key} label={g.name} /></p>
      {on && <ul className="g-more small">{g.methods.map((m) => <li key={m.key}><span>{m.name}</span><span className="muted">{m.text}</span></li>)}{!g.counted && <li><span className="muted">Shown for learning. It did not help on older test data, so it does not count.</span><Learn k="watching" /></li>}</ul>}
    </div> })}</div>
}
export function SignalDetail({ s }: { s: Signal }) {
  const e = s.explain, m = s.similar
  const [how, setHow] = useState(false)
  return <div className="detail stack g4">
    <div className="row between wrap"><span className="muted small">{MARKET[s.symbol]}, {when(s.t)}</span><Unproven proven={s.proven} /></div>
    <Verdict s={s} />
    {e && <p className="why">{e.summary}.</p>}
    <Ticket s={s} />
    <div><button className="row linkish" aria-expanded={how} onClick={() => setHow(!how)}>{how ? <ChevronDown size={14} /> : <ChevronRight size={14} />}How to enter this in MT5</button>{how && <Steps s={s} />}</div>
    {e && <>
      <section className="stack g2"><h3>{e.agree} of {e.counted} counted groups agree</h3><Groups e={e} dir={s.dir} /></section>
      <section className="stack g1"><h3>What would prove it wrong</h3><p>{e.wrong_if}</p>{e.notes.map((n) => <p key={n} className="muted">{n}</p>)}</section>
      <section className="stack g1"><h3>The market at that moment</h3><dl className="kv"><dt>Big direction <Learn k="big" /></dt><dd><Dir d={e.big_dir} /></dd><dt>Market type <Learn k="regime" /></dt><dd>{e.regime}</dd><dt>Session <Learn k="sessions" /></dt><dd>{e.session}</dd></dl></section>
    </>}
    {m && <section className="stack g1"><h3>How similar setups did</h3>{m.n ? <><p><strong className={(m.avg ?? 0) >= 0 ? 'up' : 'down'}>{rr(m.avg)}</strong> on average, {pct(m.win_rate)} winners, over {m.n} trades{few(m.n)}.</p><p className="small muted">Based on {m.what}, from {m.basis}, after costs. Past results do not promise future ones.</p></> : <p className="muted">No similar trades yet.</p>}</section>}
    {s.review && <section className="review stack g1"><h3>What went wrong</h3><p>{s.review.text}</p><p className="small muted">Pointed the wrong way: {s.review.wrong.join(', ') || 'none'}.{s.review.warned.length > 0 && ` Warned against it: ${s.review.warned.join(', ')}.`}</p></section>}
    <button className="btn" onClick={() => useApp.setState({ journalFor: s })}><NotebookPen size={15} />Log my trade</button>
  </div>
}
/** Right-hand card: the live plan, or plainly what the engine is waiting for. */
export function NowCard({ now, error }: { now?: Now; error?: string }) {
  const { app, sym, sel, selBusy, pick } = useApp(), st = app?.status
  if (selBusy && !sel) return <Loading rows={8} />
  if (sel && sel.symbol === sym) return <div className="pad"><button className="linkish small back" onClick={() => pick(null)}>Back to now</button><SignalDetail s={sel} /></div>
  if (error) return <Empty title="Could not read the market">{error}</Empty>
  if (!now) return <Loading rows={7} />
  const act = now.active[0], e = now.view
  if (act) return <div className="pad stack g3"><Verdict s={act} /><Ticket s={act} /><button className="btn" onClick={() => pick(act.id, act.kind)}>Show the reasons</button></div>
  const t = st?.state === 'disconnected' ? 'No live prices' : st?.state === 'closed' ? 'Market closed' : st?.state === 'delayed' ? 'Prices are delayed' : now.paused ? 'Paused for news' : 'No setup right now'
  const why = st?.state === 'disconnected' ? `Prices end ${whenYear(app!.markets[sym].data_end)}. ${st.via === 'cTrader' ? 'Plumbline is trying to reach cTrader.' : 'Open MT5 on your laptop and log in to go live.'}` : st?.state === 'closed' ? 'Gold and Nasdaq reopen Monday morning Malaysia time, or after the daily break.' : st?.state === 'delayed' ? 'No new price for over three minutes. Do not trade on this screen.' :
    now.paused ? `${now.next_news?.name ?? 'A high-impact event'} is close. Signals return 30 minutes after it.` : (typeof now.waiting === 'string' ? now.waiting : `The last setup began at ${when(now.waiting.since)} and its entry has passed. Waiting for a fresh one.`)
  return <div className="pad stack g4"><div className="wait"><strong>{t}</strong><p className="muted">{why}</p></div><section className="stack g2"><h3>{st?.state === 'live' || st?.state === 'playback' ? 'How the groups see it now' : 'How the groups saw the last candle'}</h3><Groups e={e} dir={now.dir} /></section></div>
}
export function Corner({ now, onOpen }: { now?: Now; onOpen?: () => void }) {
  const { app, sym, sel, ticks, tab } = useApp(), [want, set] = useState(localStorage.getItem('pl.corner') !== '0'), [short, setShort] = useState(!!tab)
  useEffect(() => setShort(!!tab), [tab])          // with a panel open below, the chart is short: fold up so candles stay visible
  const open = want && !short
  if (!now) return null
  const s = sel?.symbol === sym ? sel : now.active[0], e = s === sel && sel ? sel.explain : now.view
  if (!e) return null
  const px = ticks[sym]?.bid ?? app!.markets[sym].price, dir = s ? s.dir : now.dir
  const off = sel ? null : { disconnected: ['No live prices', `ended ${day(app!.markets[sym].data_end)}`], closed: ['Market closed', 'last candle shown'], delayed: ['Prices delayed', 'do not trade on this'] }[app!.status.state as 'closed'] ?? null
  const prog = s ? (s.result === 'open' ? rr(((px - s.entry) * s.dir) / s.risk, 1) : null) : null
  const flip = () => { setShort(false); localStorage.setItem('pl.corner', open ? '0' : '1'); set(!open) }
  return <div className="corner">
    <button className="corner-head" onClick={onOpen ?? flip} aria-expanded={open}><span className={`strong ${off ? 'warn' : s ? (s.dir > 0 ? 'up' : 'down') : ''}`}>{off ? off[0] : s ? `${word(s)}, grade ${s.grade}` : 'Wait'}</span><span className="muted small">{off ? off[1] : dir ? `${e.say} of 6 say ${dir > 0 ? 'buy' : 'sell'}` : 'No clear direction'}</span>{!onOpen && <ChevronDown size={14} className={open ? '' : 'shut'} />}</button>
    {open && !onOpen && <dl className="kv"><dt>Big direction</dt><dd><Dir d={e.big_dir} /></dd><dt>Market type</dt><dd>{e.regime}</dd><dt>Session</dt><dd>{s === sel && sel ? e.session : app!.session}</dd>
      {!sel && <><dt>Next news</dt><dd>{now.next_news ? <>{now.next_news.name}, {span(now.next_news.t - app!.status.now)}</> : now.news_status === 'failed' ? <span className="warn">Calendar unavailable</span> : 'None this week'}</dd></>}
      {s && <><dt>{s.result === 'open' ? 'Progress' : 'Result'}</dt><dd>{prog ? <span className={prog.startsWith('−') ? 'down' : 'up'}>{prog}{s.t1_t ? ', target 1 hit' : ''}</span> : <Result s={s} />}</dd></>}</dl>}
  </div>
}
