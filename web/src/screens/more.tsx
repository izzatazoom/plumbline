import { useEffect, useState } from 'react'
import { ChevronRight, Plus, Trash2 } from 'lucide-react'
import { useApp, useGet, type Page } from '../store'
import { api, TF_LABEL, type Level, type NewsRow, type Settings } from '../api'
import { clock, day, pct, price, rr, span, when } from '../time'
import { Dir, Empty, Fail, Learn, Loading, MARKET, Switch, Unproven } from '../ui/bits'

interface Plan { t: number; big: Record<string, number>; big_dir: number; regime: string; price: number; levels: (Level & { dist: number })[]; sessions: { name: string; open: boolean; start: number; end: number }[]; news: NewsRow[]; news_status: string; news_min: number; watch: string[]; tf: string }
export function GamePlan() {
  const { sym, app, rev } = useApp(), { data: d, error, busy, reload } = useGet<Plan>('/plan', { symbol: sym }, [rev]), dg = app?.markets[sym].spec.digits ?? 2, now = app?.status.now ?? 0
  if (error) return <Fail msg={error} retry={reload} />
  if (busy && !d) return <Loading rows={8} />
  if (!d) return null
  const s = d.sessions[0], names: [string, string][] = [['MN', 'Month'], ['W1', 'Week'], ['D1', 'Day'], ['H4', '4 hours'], ['H1', '1 hour']]
  return <div className="screen"><div className="scroll pad narrow stack g5">
    <div className="stack g1"><h1>{MARKET[sym]} game plan</h1><p className="muted">{s ? (s.open ? `${s.name} is open until ${clock(s.end)}.` : `${s.name} opens in ${span(s.start - now)}, at ${when(s.start)}.`) : ''}</p></div>
    <section className="stack g2"><h3>What to watch for</h3><ul className="plain-list">{d.watch.map((w) => <li key={w}>{w}</li>)}</ul></section>
    <div className="cols two"><section className="stack g1"><h3>Direction <Learn k="big" /></h3><table><tbody><tr><td className="strong">Big direction</td><td className="right"><Dir d={d.big_dir} /></td></tr>{names.map(([k, n]) => <tr key={k}><td>{n}</td><td className="right"><Dir d={d.big[k] ?? 0} /></td></tr>)}<tr><td>Market type</td><td className="right">{d.regime}</td></tr></tbody></table></section>
      <section className="stack g1"><h3>Key levels <Learn k="levels" /></h3><table><tbody>{d.levels.filter((l) => l.price >= d.price).map((l) => <tr key={l.key}><td>{l.name}</td><td className="right">{price(l.price, dg)}</td></tr>)}<tr className="now-row"><td className="strong">Price at {clock(d.t)}</td><td className="right strong">{price(d.price, dg)}</td></tr>{d.levels.filter((l) => l.price < d.price).map((l) => <tr key={l.key}><td>{l.name}</td><td className="right">{price(l.price, dg)}</td></tr>)}</tbody></table></section></div>
    <section className="stack g1"><h3>News in the next 24 hours</h3>{d.news_status === 'failed' ? <p className="warn">The news calendar could not be loaded. Check it yourself before trading.</p> : !d.news.length ? <p className="muted">No high-impact US news.</p> : <table><tbody>{d.news.map((n) => <tr key={n.t + n.name}><td>{n.name}</td><td className="right">{when(n.t)}</td></tr>)}</tbody></table>}<p className="small muted">Signals pause {d.news_min} minutes before and after.</p></section>
  </div></div>
}

export function SettingsPage() {
  const { app, saveSettings, say, theme, setTheme } = useApp(), z = app?.settings
  const [f, set] = useState<Settings | null>(z ?? null), news = useGet<{ rows: NewsRow[]; status: string; manual: NewsRow[]; note: string }>('/news')
  const [nn, setNn] = useState({ name: '', at: '' })
  useEffect(() => { if (z && !f) set(z) }, [z, f])
  if (!f) return <Loading />
  const save = async (p: Partial<Settings>) => { set({ ...f, ...p }); try { await saveSettings(p); say('Saved') } catch (e: any) { say(e.message) } }
  const setNews = async (rows: NewsRow[]) => { try { await api('/news', { rows }); news.reload(); say('Saved') } catch (e: any) { say(e.message) } }
  return <div className="screen"><div className="scroll pad narrow stack g5"><h1>Settings</h1>
    <section className="stack g3"><h2>Account</h2><div className="grid2"><label className="field"><span>Account size ($)</span><input className="input" inputMode="decimal" defaultValue={f.balance} onBlur={(e) => +e.target.value > 0 && +e.target.value !== f.balance && save({ balance: +e.target.value })} /></label>
      <label className="field"><span>Risk per trade (%), 1 at most</span><input className="input" inputMode="decimal" defaultValue={f.risk_pct} onBlur={(e) => +e.target.value > 0 && save({ risk_pct: Math.min(1, +e.target.value) })} /></label></div>
      <p className="muted small">Lot sizes always round down. Plumbline never raises the risk to make a trade fit.</p></section>
    <section className="stack g3"><h2>Display</h2><label className="field"><span>Time zone</span><select className="input" value={f.tz} onChange={(e) => save({ tz: e.target.value })}>{['Asia/Kuala_Lumpur', 'Asia/Tokyo', 'Europe/London', 'America/New_York', 'UTC'].map((t) => <option key={t} value={t}>{t.replace('_', ' ').split('/').pop()}</option>)}</select></label>
      <label className="field"><span>Address on your phones (for links in alerts)</span><input className="input" inputMode="url" placeholder="https://…ts.net" defaultValue={f.app_url} onBlur={(e) => e.target.value !== f.app_url && save({ app_url: e.target.value.trim() })} /></label>
      <Switch on={theme === 'light'} set={() => setTheme(theme === 'light' ? 'dark' : 'light')}>Light theme</Switch></section>
    <section className="stack g3"><h2>News times</h2><p className="muted">{news.data?.status === 'failed' ? 'The free calendar could not be loaded, so add big events by hand.' : 'High-impact US events load from a free calendar. Add your own if one is missing.'}</p>
      {(news.data?.manual ?? []).map((n) => <div key={n.t + n.name} className="row between"><span>{n.name}, {when(n.t)}</span><button className="icon" aria-label={`Remove ${n.name}`} onClick={() => setNews(news.data!.manual.filter((x) => x !== n))}><Trash2 size={15} /></button></div>)}
      <form className="row wrap" onSubmit={(e) => { e.preventDefault(); if (nn.name && nn.at) { setNews([...(news.data?.manual ?? []), { name: nn.name, t: Math.floor(new Date(nn.at).getTime() / 1000) }]); setNn({ name: '', at: '' }) } }}><input className="input grow" placeholder="Event name" aria-label="Event name" value={nn.name} onChange={(e) => setNn({ ...nn, name: e.target.value })} /><input className="input date" type="datetime-local" aria-label="Event time on this device" value={nn.at} onChange={(e) => setNn({ ...nn, at: e.target.value })} /><button className="btn"><Plus size={15} />Add</button></form></section>
    <button className="btn" onClick={() => useApp.setState({ tour: true, page: 'chart' })}>Show the tour again</button>
  </div></div>
}
const b64 = (s: string) => Uint8Array.from(atob((s + '='.repeat((4 - (s.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0))
export function AlertsPage() {
  const { app, saveSettings, say, rev } = useApp(), a = useGet<{ mode: string; rows: { n: number; t: number; kind: string; text: string; ok: number }[] }>('/alerts', {}, [rev])
  const push = async () => {
    try {
      if (!('serviceWorker' in navigator) || !('PushManager' in window)) return say('This browser cannot receive push alerts. On iPhone, add the app to your home screen first.')
      if ((await Notification.requestPermission()) !== 'granted') return say('Notifications are turned off for this site.')
      const { key } = await api('/push/key'), reg = await navigator.serviceWorker.ready
      await api('/push/subscribe', (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(key) })).toJSON()); say('This device will get alerts')
    } catch (e: any) { say(e.message || 'Push needs a secure (https) address.') }
  }
  const tg = a.data?.mode === 'telegram'
  return <div className="screen"><div className="scroll pad narrow stack g5"><div className="stack g2"><h1>Alerts</h1><p className="lede">{tg ? `Telegram is connected. ${app?.settings.grade_b ? 'All signals go' : 'A and A+ signals go'} to your phone.` : 'Practice mode: alerts are written here and to a file, not to your phone. Add your Telegram details to the .env file to make them real. NEEDS_YOU.md has the steps.'}</p></div>
    <div className="row wrap"><button className="btn primary" onClick={async () => { try { const r = await api('/alerts/test', {}); say(r.ok ? (tg ? 'Sent to Telegram' : 'Test alert written below') : 'Telegram did not accept it. Check the details in .env.'); a.reload() } catch (e: any) { say(e.message) } }}>Send a test alert</button><button className="btn" onClick={push}>Use push on this device</button></div>
    <div><Switch on={!!app?.settings.grade_b} set={() => saveSettings({ grade_b: !app?.settings.grade_b }).catch((e) => say(e.message))}>Also alert me for grade B</Switch><p className="small muted indent">Almost every signal so far was a B. With this off, expect very few alerts.</p></div>
    <div><Switch on={!!app?.settings.moves} set={() => saveSettings({ moves: !app?.settings.moves }).catch((e) => say(e.message))}>Warn me about sudden moves</Switch><p className="small muted indent">When gold or Nasdaq jumps or drops far more than normal, with the news that may be behind it. Expect a few a week. It is not a trade signal.</p></div>
    <div><Switch on={!!app?.settings.panel} set={() => saveSettings({ panel: !app?.settings.panel }).catch((e) => say(e.message))}>Tell me when most strategies agree</Switch><p className="small muted indent">When two thirds of the strategies with a view point the same way. Expect three or four a week. It is an opinion count, not a trade signal.</p></div>
    <div><Switch on={!!app?.settings.forming} set={() => saveSettings({ forming: !app?.settings.forming }).catch((e) => say(e.message))}>Tell me when a setup is forming</Switch><p className="small muted indent">Early notice only, with no entry. It may come to nothing.</p></div>
    <section className="stack g2"><h2>Recent alerts</h2>{a.error ? <Fail msg={a.error} retry={a.reload} /> : !a.data ? <Loading /> : !a.data.rows.length ? <p className="muted">No alerts yet.</p> : a.data.rows.map((r) => <div key={r.n} className="alert"><div className="small muted">{when(r.t)}{r.ok ? '' : ', not delivered'}</div><pre>{r.text}</pre></div>)}</section></div></div>
}
/** How long the count really takes, in plain words. */
const pace = (n: Record<string, { trades: number; per_week?: number }>) => {
  const t = (['XAUUSD', 'NAS100'] as const).filter((s) => n[s].per_week).map((s) => { const w = n[s].trades / n[s].per_week!; return `${MARKET[s]}: ${w > 104 ? `about ${Math.round(w / 52)} years` : `about ${Math.ceil(w)} weeks`}` })
  return t.length ? `At the backtest's pace this takes a long time. ${t.join('. ')}.` : ''
}
export function DemoPage() {
  const { say, rev, app } = useApp(), { data: d, error, busy, reload } = useGet<any>('/demo', {}, [rev])
  if (error) return <Fail msg={error} retry={reload} />
  if (busy && !d) return <Loading />
  const r = d.report, syms = ['XAUUSD', 'NAS100'] as const, left = d.expiry ? Math.ceil((new Date(d.expiry).getTime() - Date.now()) / 86400000) : null
  return <div className="screen"><div className="scroll pad narrow stack g5"><div className="stack g2"><h1>Demo test</h1><p className="lede">{r.running ? `Day ${Math.floor(r.days) + 1} of at least ${r.min_days}. ${r.why}` : 'Every live signal is recorded and compared with the backtest. Settings are frozen. If they change, the count starts again.'}</p></div>
    {!r.running && <div className="stack g2"><button className="btn primary big" onClick={async () => { try { await api('/demo/start', {}); reload(); say('Demo test started') } catch (e: any) { say(e.message) } }}>Start the demo test</button></div>}
    {r.running && <p className="verdict-line">Verdict so far: <strong>{r.verdict}</strong></p>}
    <section className="stack g2"><h2>Trades needed for a fair answer</h2><table><thead><tr><th></th><th className="right">Done</th><th className="right">Needed</th><th className="right">Per week</th><th className="right">Average</th></tr></thead><tbody>{syms.map((s) => { const m = r.markets?.[s]; return <tr key={s}><td>{MARKET[s]}<div className="small"><Unproven proven={app?.markets[s].proven} /></div></td><td className="right">{m?.summary.n ?? 0}</td><td className="right">{d.needed[s].trades}</td><td className="right">{d.needed[s].per_week?.toFixed(1) ?? '–'}</td><td className="right">{rr(m?.summary.avg)}{m?.expected && <div className="small muted">normal: {rr(m.expected[0])} to {rr(m.expected[2])}</div>}</td></tr> })}</tbody></table><p className="small muted">{pace(d.needed)} Four weeks shows that prices, alerts and your own steps work. It cannot show that the strategy makes money.</p></section>
    {r.hours && <p className="muted">The engine was off for {r.hours.missed_hours} of {r.hours.open_hours} market hours, so signals in that time were missed.</p>}
    <section className="stack g2"><h2>Demo account</h2><p className="muted">The balance in Settings must match your MT5 demo account, or the lot sizes will be wrong. A large demo balance can take trades that a small real account cannot. MT5 demo accounts can expire.</p><label className="field"><span>Expiry date of your demo account</span><input className="input date" type="date" defaultValue={d.expiry ?? ''} onChange={async (e) => { await api('/demo/expiry', { date: e.target.value }); reload() }} /></label>{left != null && left < 10 && <p className="notice">{left < 0 ? 'Your demo account has expired. Open a new one in MT5.' : `Your demo account expires in ${left} days. Open a new one before then.`}</p>}</section>
  </div></div>
}
export function More() {
  const go = (page: Page) => useApp.setState({ page }), { app, sym } = useApp()
  const rows: [Page, string, string][] = [['replay', 'Replay', 'Practise on past days without seeing the future'], ['panel', 'Strategy vote', 'What 24 well-known strategies say right now'], ['plan', 'Game plan', 'Direction, levels and news before a session'], ['track', 'Track record', 'Results, wins and losses'], ['backtest', 'Backtest', app ? `${MARKET[sym]}: ${app.markets[sym].verdict}` : ''], ['lessons', 'Lessons', 'What each setup teaches, and what is only luck'], ['demo', 'Demo test', 'Four weeks of live checking'], ['alerts', 'Alerts', 'Telegram, push and test message'], ['settings', 'Settings', 'Account size, risk, time zone, theme']]
  return <div className="screen"><div className="scroll"><nav className="menu-list">{rows.map(([p, n, t]) => <button key={p} className="li" onClick={() => go(p)}><span className="grow"><span className="strong">{n}</span><span className="small muted block">{t}</span></span><ChevronRight size={16} className="dim" /></button>)}</nav></div></div>
}
export const labelTf = TF_LABEL
export { day, pct, Empty }
