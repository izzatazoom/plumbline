import { useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, FastForward, Pause, Play, StepForward } from 'lucide-react'
import { useApp, useGet, useMobile } from '../store'
import { api, TF_LABEL, type Explain, type Signal, type Sym, type TF } from '../api'
import { ChartCore, type Bar } from '../chart/core'
import { pct } from '../time'
import { Empty, Equity, Learn, Loading, MARKET } from '../ui/bits'
import { Groups } from '../ui/signal'
import { Legend } from '../chart/ChartView'
import { Pick } from './lists'

interface Started { id: string; symbol: Sym; tf: TF; hidden: boolean; candles: number[][]; sessions: number[]; levels: any[]; left: number; date: string | null }
interface Answer { correct: boolean; right: number; explain: Explain; score: number; asked: number; signal?: Signal; text?: string }
const bar = (a: number[]): Bar => ({ t: a[0], o: a[1], h: a[2], l: a[3], c: a[4], v: a[5] ?? null })
const side = (d: number) => (d > 0 ? 'Buy' : d < 0 ? 'Sell' : 'Skip')

export function Replay() {
  const mobile = useMobile(), { sym, theme, say } = useApp(), dg = useApp((s) => s.app?.markets[sym].spec.digits ?? 2)
  const el = useRef<HTMLDivElement>(null), core = useRef<ChartCore | null>(null), ses = useRef<{ a: number; b: number; s: number }[]>([])
  const [r, setR] = useState<Started | null>(null), [busy, setBusy] = useState(false), [play, setPlay] = useState(false), [fast, setFast] = useState(false), [ask, setAsk] = useState(false)
  const [ans, setAns] = useState<Answer | null>(null), [res, setRes] = useState<any>(null), [done, setDone] = useState<any>(null), [left, setLeft] = useState(0), [score, setScore] = useState([0, 0]), [day, setDay] = useState(''), [mk, setMk] = useState<Sym>(sym), [cur, setCur] = useState<[Bar | null, Bar | null]>([null, null])
  const prog = useGet<any>(r ? null : '/replay/progress'), lock = useRef(false)

  useEffect(() => { if (!r) return; const c = new ChartCore(el.current!); core.current = c; c.hideDates = r.hidden
    const b = r.candles.map(bar), sec = b[1].t - b[0].t; ses.current = []
    r.sessions.forEach((s, i) => { const l = ses.current[ses.current.length - 1]; if (s < 0) return; if (l && l.s === s && b[i].t - l.b <= sec) l.b = b[i].t + sec; else ses.current.push({ a: b[i].t, b: b[i].t + sec, s }) })
    c.setBars(b, r.tf, dg, mobile ? 60 : 110); c.overlay.set({ sessions: [...ses.current], levels: r.levels }); setCur([b[b.length - 1], b[b.length - 2]])
    return () => { c.destroy(); core.current = null } }, [r, mobile, dg])
  useEffect(() => { core.current?.theme() }, [theme])

  const start = async (random: boolean) => { setBusy(true); try { const x = await api<Started>('/replay', random ? { symbol: mk } : { symbol: mk, day }); setAns(null); setRes(null); setDone(null); setAsk(false); setScore([0, 0]); setLeft(x.left); setR(x); setPlay(true) } catch (e: any) { say(e.message) } setBusy(false) }
  const step = async () => {
    if (!r || lock.current || ask || done) return
    lock.current = true
    try { const x = await api<any>(`/replay/${r.id}/step`, {}); const c = core.current
      if (x.done) { setDone(x); setPlay(false) } else if (x.bar && c) {
        const b = bar(x.bar), sec = b.t - c.bars[c.bars.length - 1].t; const stick = c.atEnd(); setCur([b, c.bars[c.bars.length - 1]]); c.update(b); if (!stick) c.toEnd(); setLeft(x.left)
        const l = ses.current[ses.current.length - 1]; if (x.session >= 0) { if (l && l.s === x.session && b.t - l.b <= sec) l.b = b.t + sec; else ses.current.push({ a: b.t, b: b.t + sec, s: x.session }) } c.overlay.set({ sessions: [...ses.current], ...(x.levels ? { levels: x.levels } : {}) })
        if (x.result) { setRes(x.result); setPlay(false) } if (x.ask) { setAsk(true); setPlay(false); setAns(null); setRes(null); c.overlay.set({ trade: null, reasons: [], markers: [] }) } }
    } catch (e: any) { say(e.message); setPlay(false) } finally { lock.current = false }
  }
  const go = useRef(step); go.current = step
  useEffect(() => { if (!play) return; const t = setInterval(() => go.current(), fast ? 120 : 520); return () => clearInterval(t) }, [play, fast])
  const answer = async (choice: number) => { if (!r) return; try { const a = await api<Answer>(`/replay/${r.id}/answer`, { choice }); setAsk(false); setAns(a); setScore([a.score, a.asked]); const c = core.current!; const s = a.signal
    c.overlay.set({ reasons: a.explain.drawings, trade: s ? { dir: s.dir, t0: s.t - 1, t1: s.t + 30 * 1800, entry: s.entry, stop: s.stop, t1p: s.t1, t2p: s.t2, single: s.plan === 'one', tp: s.t2 } : null, markers: s ? [{ id: 'x', t: s.t - 1, dir: s.dir, grade: s.grade, result: 'open', faded: false, selected: true }] : [] }) } catch (e: any) { say(e.message) } }
  useEffect(() => { const f = (e: KeyboardEvent) => { if (!r || (e.target as HTMLElement).closest('input,textarea,select')) return; if (ask) { if (e.key === 'b') answer(1); if (e.key === 's') answer(-1); if (e.key === 'k') answer(0); return } if (e.key === ' ') { e.preventDefault(); setPlay((p) => !p) } if (e.key === 'ArrowRight') { e.preventDefault(); go.current() } }; addEventListener('keydown', f); return () => removeEventListener('keydown', f) })

  if (!r) { const p = prog.data
    return <div className="screen"><div className="scroll pad narrow stack g5"><div className="stack g2"><h1>Practise on the past</h1><p className="lede">A past day plays candle by candle. When it pauses, choose buy, sell or skip before you see what the system thought. Some pauses have no setup, so skipping can be right.</p></div>
      <Pick v={mk} set={setMk} opts={[['XAUUSD', 'Gold'], ['NAS100', 'Nasdaq']]} />
      <div className="row wrap g3"><button className="btn primary big" disabled={busy} onClick={() => start(true)}>{busy ? 'Finding a day…' : 'Random day, date hidden'}</button><span className="muted">or</span><input className="input date" type="date" min="2014-06-02" max="2026-11-12" value={day} aria-label="Pick a day" onChange={(e) => setDay(e.target.value)} /><button className="btn big" disabled={!day || busy} onClick={() => start(false)}>Play this day</button></div>
      <hr className="hr" /><section className="stack g3"><h2>Your progress</h2>{!p ? <Loading rows={3} /> : !p.total ? <p className="muted">No answers yet. After about ten, you will see how your reading improves and which setups trip you up.</p> : <><p><strong>{p.correct} of {p.total}</strong> right ({pct(p.correct / p.total)}).{p.total < 30 && <span className="warn"> Too few answers to draw conclusions yet.</span>}</p>
        {p.weak.length > 0 && <table><thead><tr><th>Hardest for you first</th><th className="right">Answers</th><th className="right">Right</th></tr></thead><tbody>{p.weak.map((w: any) => <tr key={w.name}><td>{w.name}</td><td className="right">{w.n}</td><td className="right">{w.right}%</td></tr>)}</tbody></table>}</>}</section></div></div> }

  const panel = done ? <div className="stack g3"><h2>Day finished</h2><p>You got <strong>{done.score} of {done.asked}</strong> right.{r.hidden && ` The day was ${done.date}.`}</p><div className="row"><button className="btn primary" onClick={() => start(true)}>Another day</button><button className="btn" onClick={() => setR(null)}>Finish</button></div></div>
    : ask ? <div className="stack g3"><h2>What would you do here?</h2><p className="muted">Look at the direction, the nearest level and the last few candles.</p><div className="answers"><button className="btn big buy" onClick={() => answer(1)}><ArrowUp size={17} />Buy</button><button className="btn big sell" onClick={() => answer(-1)}><ArrowDown size={17} />Sell</button><button className="btn big" onClick={() => answer(0)}>Skip</button></div></div>
    : ans ? <div className="stack g3"><div><h2 className={ans.correct ? 'up' : 'down'}>{ans.correct ? 'You read it the same way' : `The system said ${side(ans.right).toLowerCase()}`}</h2>{ans.signal ? <p>Grade {ans.signal.grade} {side(ans.right).toLowerCase()}. {ans.explain.summary}.</p> : <p>{ans.text}</p>}</div>{res && <p className="notice plain-n">{res.text}</p>}{!res && ans.signal && <p className="muted">Press play to see how it ended.</p>}<Groups e={ans.explain} dir={ans.right || ans.explain.big_dir} /></div>
    : <div className="stack g2"><h2>Watch the market</h2><p className="muted">It pauses when there is something to decide. <Learn k="big" /></p></div>
  return <div className={`replay ${mobile ? 'm' : ''}`}><div className="replay-chart"><div ref={el} className="chart" /><div className="legend"><div className="legend-name">{MARKET[r.symbol]}<span>{TF_LABEL[r.tf]}</span><span>{r.hidden ? 'Date hidden' : r.date}</span></div>{!mobile && <Legend bar={cur[0]} prev={cur[1]} digits={dg} />}</div>
      <div className="transport"><button className="icon" onClick={() => setPlay(!play)} disabled={ask || !!done} aria-label={play ? 'Pause' : 'Play'}>{play ? <Pause size={18} /> : <Play size={18} />}</button><button className="icon" onClick={step} disabled={ask || play || !!done} aria-label="Next candle"><StepForward size={18} /></button><button className={`icon ${fast ? 'on' : ''}`} onClick={() => setFast(!fast)} aria-label="Fast" aria-pressed={fast}><FastForward size={18} /></button><span className="small muted">{left} candles left</span><span className="small">Score {score[0]}/{score[1]}</span><button className="btn" onClick={() => { setPlay(false); setR(null) }}>Exit</button></div></div>
    <aside className="replay-side scroll">{panel}</aside></div>
}
export { Empty, Equity }
