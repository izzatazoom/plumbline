import { useEffect, useLayoutEffect, useState } from 'react'
import { get, type Signal } from '../api'
import { useApp, useMobile } from '../store'
import { price } from '../time'
import { MARKET } from './bits'

/** First-time tour on a real past signal, ending with how to enter it in MT5. */
export function Tour() {
  const { tour, sel, pick, set, app } = useApp(), mobile = useMobile(), [i, setI] = useState(0), [box, setBox] = useState<DOMRect | null>(null), [ready, setReady] = useState(false)
  const done = () => { localStorage.setItem('pl.toured', '1'); setI(0); setReady(false); set({ tour: false, sel: null }) }
  useEffect(() => { if (!tour || !app || ready) return; const sym = useApp.getState().sym
    get<Signal[]>('/signals', { symbol: sym, kind: 'backtest', limit: 200 }).then(async (r) => { const x = r.find((q) => q.result === 'win' && q.grade !== 'B') ?? r.find((q) => q.result === 'win') ?? r[0]; if (x) await pick(x.id, 'backtest'); setReady(true) }).catch(() => setReady(true)) }, [tour, app, ready, pick])
  const s = sel, dg = app?.markets[sel?.symbol ?? 'XAUUSD'].spec.digits ?? 2, bs = s && s.dir > 0 ? 'buy' : 'sell'
  const steps: { at: string; t: string; b: string }[] = s ? [
    { at: '.chart-wrap', t: 'A real signal from the past', b: `This is ${MARKET[s.symbol]}. The arrow marks a ${bs} signal. Green is the possible profit, red is the possible loss. It ended as a ${s.result}, and most do not end this neatly.` },
    { at: mobile ? '.sheet .verdict' : '.verdict', t: 'Three things to read first', b: `Buy or sell, how good it is, and what to do next. Here: ${bs}, grade ${s.grade}. A live signal also shows the time you must enter before.` },
    { at: mobile ? '.sheet .groups' : '.groups', t: 'Why it said so', b: 'Six groups vote. Tap one to see its reasons. The same reasons are drawn on the chart. The small question mark explains any term.' },
    { at: mobile ? '.sheet .ticket' : '.ticket', t: 'How to enter it in MT5', b: `Open ${MARKET[s.symbol]} in MT5 and set the volume to ${s.size.lots}. Paste the stop loss, ${price(s.stop, dg)}, and the take profit, ${price(s.tp, dg)}. Then tap ${s.dir > 0 ? 'Buy' : 'Sell'}. Plumbline never places a trade for you.` },
    { at: mobile ? '.sheet .tag.warn' : '.wl-foot .tag.warn', t: s.proven ? 'Keep it small' : 'Not proven yet', b: s.proven ? 'It passed its test, but losses still come. Never risk more than 1%.' : 'This strategy has not passed its test on unseen data, so it is marked Unproven. Practise on demo. Do not use real money.' },
  ] : []
  const at = steps[i]?.at
  useLayoutEffect(() => { if (!tour || !at) return; const el = document.querySelector(at); el?.scrollIntoView({ block: 'center' }); const f = () => setBox(document.querySelector(at)?.getBoundingClientRect() ?? null); f(); const t = setInterval(f, 250); return () => clearInterval(t) }, [tour, at, ready, i])
  if (!tour || !ready || !steps.length) return null
  const x = steps[i], W = Math.min(340, innerWidth - 24), big = box && box.height > innerHeight * .5
  const below = box && !big && box.bottom + 230 < innerHeight
  const st = !box || big ? { left: (innerWidth - W) / 2, bottom: mobile ? 84 : 60 } : mobile ? (box.top > innerHeight / 2 ? { left: 12, top: Math.max(12, box.top - 220) } : { left: 12, top: Math.min(innerHeight - 230, box.bottom + 12) }) : { left: Math.max(12, box.left - W - 16), top: Math.min(innerHeight - 240, Math.max(12, box.top)) }
  return <div className="tour" data-below={!!below}>{box && <div className="ring" style={{ left: box.left - 4, top: box.top - 4, width: box.width + 8, height: box.height + 8 }} />}
    <div className="tour-card" role="dialog" aria-label={x.t} style={{ width: W, ...st }}><strong>{x.t}</strong><p>{x.b}</p><div className="row between"><button className="linkish" onClick={done}>Skip</button><span className="small muted">{i + 1} of {steps.length}</span><button className="btn primary" onClick={() => (i + 1 < steps.length ? setI(i + 1) : done())}>{i + 1 < steps.length ? 'Next' : 'Start'}</button></div></div></div>
}
