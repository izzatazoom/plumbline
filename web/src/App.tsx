import { useCallback, useEffect, useRef, useState } from 'react'
import { ChartView } from './chart/ChartView'
import { api, TFS, type Now } from './api'
import { connect, useApp, useGet, useMobile } from './store'
import { LearnCard, Modal, Sheet } from './ui/bits'
import { Corner, NowCard } from './ui/signal'
import { BottomBar, Keys, PhoneTabs, PhoneTop, Tools, TopBar, Watchlist } from './ui/shell'
import { Backtest, Signals, Track } from './screens/lists'
import { Journal, LogTrade } from './screens/journal'
import { Replay } from './screens/replay'
import { PanelPage } from './screens/panel'
import { Lessons } from './screens/lessons'
import { Today } from './screens/today'
import { AlertsPage, DemoPage, GamePlan, More, SettingsPage } from './screens/more'
import { Tour } from './ui/tour'

function Login({ configured }: { configured?: boolean }) {
  const [pw, set] = useState(''), [err, setErr] = useState('')
  return <form className="login stack g4" onSubmit={async (e) => { e.preventDefault(); try { await api('/login', { password: pw }); location.reload() } catch (x: any) { setErr(x.message) } }}>
    <h1>Plumbline</h1>{configured === false ? <p>Phone access is off. On your laptop, set APP_PASSWORD in the .env file and start Plumbline again.</p> : <><label className="field"><span>Password</span><input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => set(e.target.value)} autoFocus /></label>{err && <p className="down" role="alert">{err}</p>}<button className="btn primary big">Open</button></>}</form>
}
const typing = (e: KeyboardEvent) => !!(e.target as HTMLElement).closest?.('input,textarea,select') || e.ctrlKey || e.metaKey || e.altKey

export default function App() {
  const s = useApp(), { app, error, login, sym, page, tab, side, sel, toast, tour, rev } = s, mobile = useMobile()
  const [sheet, setSheet] = useState(false), [keys, setKeys] = useState(false), [stab, setStab] = useState<'now' | 'plan' | 'today'>('now'), [res, setRes] = useState<{ x: number; y: number; w: number; h: number }[]>([])
  const [beat, setBeat] = useState(0), now = useGet<Now>(app ? '/now' : null, { symbol: sym }, [rev, beat]), area = useRef<HTMLDivElement>(null)
  const closeSheet = useCallback(() => { setSheet(false); useApp.getState().pick(null) }, [])

  useEffect(() => {
    const lg = (e: Event) => useApp.setState({ login: (e as CustomEvent).detail }); addEventListener('pl-login', lg)
    const st = useApp.getState(); st.refresh().then(() => {
      const id = new URLSearchParams(location.search).get('signal'); if (id) { st.pick(id); history.replaceState(null, '', '/') } else if (!localStorage.getItem('pl.toured') && useApp.getState().app) useApp.setState({ tour: true, page: 'chart' })
    })
    const off = connect(), iv = setInterval(() => useApp.getState().refresh(), 20000)
    let last = 0; const mv = (e: Event) => { const m = (e as CustomEvent).detail; if (m.type === 'minute' && Date.now() - last > 4000) { last = Date.now(); setBeat((b) => b + 1) } }; addEventListener('pl-live', mv)
    const vis = () => { if (!document.hidden) { useApp.getState().refresh(); setBeat((b) => b + 1) } }; document.addEventListener('visibilitychange', vis)
    return () => { removeEventListener('pl-login', lg); removeEventListener('pl-live', mv); document.removeEventListener('visibilitychange', vis); clearInterval(iv); off() }
  }, [])
  useEffect(() => { if (sel && mobile) setSheet(true) }, [sel, mobile])
  // keep chart labels out from under the legend and corner panel
  useEffect(() => {
    const el = area.current; if (!el) return
    const f = () => { const o = el.getBoundingClientRect(); setRes((old) => { const n = [...el.querySelectorAll('.legend, .corner')].map((x) => { const r = x.getBoundingClientRect(); return { x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height } }); return JSON.stringify(n) === JSON.stringify(old) ? old : n }) }
    const ro = new ResizeObserver(f); el.querySelectorAll('.legend, .corner').forEach((x) => ro.observe(x)); ro.observe(el); f(); return () => ro.disconnect()
  }, [now.data, sel, mobile, page, app])
  useEffect(() => {
    if (mobile) return
    const f = (e: KeyboardEvent) => { if (typing(e) || document.querySelector('.modal-wrap, .tour')) return; const st = useApp.getState(), k = e.key.toLowerCase()
      if (k === '?') return setKeys(true); if (k === 'r') return st.set({ page: st.page === 'replay' ? 'chart' : 'replay' })
      if (st.page === 'replay') return
      if (k >= '1' && k <= '9') st.setTf(TFS[+k - 1]); else if (k === 'g') st.setSym('XAUUSD'); else if (k === 'n') st.setSym('NAS100'); else if (k === 'b') st.set({ tab: st.tab ? null : 'signals' }); else if (k === 's') st.set({ side: !st.side })
      else if (k === 't') st.set({ tool: 'line' }); else if (k === 'h') st.set({ tool: 'hline' }); else if (k === 'x') st.set({ tool: 'box' }); else if (k === 'm') st.set({ tool: 'measure' }); else if (k === 'escape') { if (st.tool !== 'cross') st.set({ tool: 'cross' }); else if (st.sel) st.pick(null) } }
    addEventListener('keydown', f); return () => removeEventListener('keydown', f)
  }, [mobile])

  if (login) return <Login configured={login.configured} />
  if (!app) return <div className="boot">{error ? <div className="empty"><strong>Plumbline is not running</strong><p>{error}</p><button className="btn" onClick={() => s.refresh()}>Try again</button></div> : <span className="muted">Loading prices…</span>}</div>

  const chart = <div className="chart-area" ref={area}><ChartView mobile={mobile} reserve={res} /><Corner now={now.data} onOpen={mobile ? () => setSheet(true) : undefined} /></div>
  const extra = <><LearnCard /><LogTrade /><Tour />{toast && <div className="toast" role="status">{toast}</div>}</>
  if (mobile) {
    const P = { today: Today, signals: Signals, replay: Replay, journal: Journal, more: More, plan: GamePlan, track: Track, backtest: Backtest, lessons: Lessons, panel: PanelPage, settings: SettingsPage, demo: DemoPage, alerts: AlertsPage }[page as 'more']
    const mk = ['signals', 'plan', 'track', 'backtest', 'lessons', 'panel'].includes(page)
    return <div className={`phone ${sheet && page === 'chart' ? 'with-sheet' : ''}`}>{page === 'chart' ? <PhoneTop /> : mk ? <PhoneTop /> : null}<main className={page === 'chart' ? '' : 'hide'}>{chart}</main>{page !== 'chart' && <main><P /></main>}<PhoneTabs />
      <Sheet open={sheet && page === 'chart'} close={closeSheet} title={sel ? 'Signal' : 'Right now'}><NowCard now={now.data} error={now.error} /></Sheet>{extra}</div>
  }
  const back = () => s.set({ page: 'chart' }), T = tab ? { signals: Signals, track: Track, journal: Journal, backtest: Backtest, lessons: Lessons, panel: PanelPage }[tab] : null
  return <div className="desk"><TopBar />
    {page === 'replay' ? <Replay /> : <div className={`work ${side ? '' : 'noside'}`}><Tools /><div className="center">{chart}<BottomBar>{T && <T />}</BottomBar></div>
      {side && <aside className="side"><Watchlist /><div className="tabs" role="tablist"><button role="tab" aria-selected={stab === 'now'} className={stab === 'now' || sel ? 'on' : ''} onClick={() => setStab('now')}>Signal</button><button role="tab" aria-selected={stab === 'plan'} className={stab === 'plan' && !sel ? 'on' : ''} onClick={() => { s.pick(null); setStab('plan') }}>Game plan</button><button role="tab" aria-selected={stab === 'today'} className={stab === 'today' && !sel ? 'on' : ''} onClick={() => { s.pick(null); setStab('today') }}>Today</button></div><div className="scroll side-body">{stab === 'plan' && !sel ? <GamePlan /> : stab === 'today' && !sel ? <Today /> : <NowCard now={now.data} error={now.error} />}</div></aside>}</div>}
    <Modal open={page === 'settings'} close={back} title="Settings"><SettingsPage /></Modal><Modal open={page === 'alerts'} close={back} title="Alerts"><AlertsPage /></Modal><Modal open={page === 'demo'} close={back} title="Demo test"><DemoPage /></Modal>
    <Keys open={keys} close={() => setKeys(false)} />{extra}{tour ? null : null}</div>
}
