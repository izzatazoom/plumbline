export type Sym = 'XAUUSD' | 'NAS100'
export type TF = 'M1' | 'M5' | 'M15' | 'M30' | 'H1' | 'H4' | 'D1' | 'W1' | 'MN'
export const TFS: TF[] = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1', 'W1', 'MN']
export const TF_LABEL: Record<TF, string> = { M1: '1m', M5: '5m', M15: '15m', M30: '30m', H1: '1h', H4: '4h', D1: 'D', W1: 'W', MN: 'M' }
export const TF_SEC: Record<TF, number> = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400, D1: 86400, W1: 604800, MN: 2592000 }

export interface Size { lots: number; fits: boolean; risk_usd: number; risk_pct: number; can_split: boolean; half_lots: number | null; need_balance: number; need_balance_split: number; verified: boolean }
export interface Sum { n: number; win_rate?: number; avg?: number; total?: number; avg_win?: number | null; avg_loss?: number | null; pf?: number | null; max_dd?: number; streak?: number; t?: number }
export interface Signal {
  id: string; symbol: Sym; tf: TF; t: number; dir: 1 | -1; grade: 'A+' | 'A' | 'B'; agree: number; avail: number; votes: number[]; regime: number; session: number
  entry: number; stop: number; t1: number; t2: number; tp: number; risk: number; plan: 'one' | 'two'; single: boolean; expires: number; flat: number; limit: number
  status: string; result: 'win' | 'loss' | 'breakeven' | 'expired' | 'open'; r: number | null; exit_t: number; t1_t: number; best: number | null; fill: number | null
  size: Size; proven: boolean; kind: string; unseen: number; source: string; explain?: Explain; similar?: Sum & { what: string; basis: string; few: boolean }; review?: { wrong: string[]; warned: string[]; text: string }
}
export interface Method { key: string; name: string; vote: number; text: string }
export interface Group { key: string; name: string; vote: number; counted: boolean; methods: Method[] }
export interface Drawing { kind: 'break' | 'zone' | 'sweep' | 'line' | 'range' | 'level' | 'curve'; layer: string; label: string; dir: number; t?: number; t1?: number; t2?: number; price?: number; tip?: number; top?: number; bottom?: number; p1?: number; p2?: number; points?: [number, number][] }
export interface Level { key: string; price: number; name: string; rank?: number }
export interface Explain { summary: string; groups: Group[]; agree: number; counted: number; say: number; available: number; big: Record<string, number>; big_dir: number; regime: string; session: string; wrong_if: string; notes: string[]; drawings: Drawing[]; levels: Level[]; next_level_r: number | null }
export interface MarketInfo { name: string; price: number; ask: number | null; prev_close: number | null; tf: TF; verdict: string; proven: boolean; counted: string[]; plan: string; version: string; data_end: number; spec: { digits: number; min_lot: number; lot_step: number; verified: boolean; note: string; contract_size: number } }
export interface Status { state: 'live' | 'playback' | 'closed' | 'delayed' | 'disconnected'; error: string | null; market_open: boolean; now: number; last_tick: number; source: string; label: string; via?: string; news: string; alerts: string; kind: string }
export interface AppState { status: Status; settings: Settings; session: string; markets: Record<Sym, MarketInfo> }
export interface Settings { balance: number; risk_pct: number; tz: string; forming: boolean; grade_b: boolean; moves: boolean; panel: boolean; app_url: string }
export interface NewsRow { t: number; name: string; manual?: boolean }
export interface Now { t: number; dir: number; grade: string; view: Explain; active: Signal[]; next_news: NewsRow | null; paused: boolean; news_status: string; waiting: string | { since: number } }
export interface Page { t: number[]; o: number[]; h: number[]; l: number[]; c: number[]; v: (number | null)[]; more: boolean; end: number }

export class ApiError extends Error { status: number; constructor(m: string, s: number) { super(m); this.status = s } }

export async function api<T = any>(path: string, body?: unknown, method?: string): Promise<T> {
  let r: Response
  try {
    r = await fetch('/api' + path, body !== undefined || method ? { method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) } : undefined)
  } catch { throw new ApiError('Cannot reach Plumbline. Check that it is running on your laptop.', 0) }
  if (!r.ok) {
    const d = await r.json().catch(() => ({}))
    if (r.status === 401) window.dispatchEvent(new CustomEvent('pl-login', { detail: d }))
    throw new ApiError(typeof d.detail === 'string' ? d.detail : 'Something went wrong on the server.', r.status)
  }
  return r.json()
}
const q = (o: Record<string, unknown>) => '?' + Object.entries(o).filter(([, v]) => v !== undefined && v !== null).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')
export const get = <T = any>(path: string, params: Record<string, unknown> = {}) => api<T>(path + (Object.keys(params).length ? q(params) : ''))
