// jarvis-os: modules, the Store, Markets and the approvals inbox (/v1/personal/...).
import { personalCall as call } from '../personal/api';

export interface ModuleEntry {
  id: string;
  name: string;
  summary: string;
  /** False: planned, shown as "coming soon". */
  available: boolean;
  enabled: boolean;
  connected?: boolean;
}

export interface StoreStatus {
  enabled: boolean;
  connected: boolean;
  method: '' | 'app' | 'token';
  shop: string;
  shop_name: string;
  currency: string;
  timezone: string;
  low_stock_threshold: number;
  scopes: string[];
}

export interface Sales {
  period: string;
  orders: number;
  revenue: number;
  refunded: number;
  average_order: number;
  best_sellers: { title: string; units: number; sales: number }[];
  gross_profit: number | null;
  profit_coverage: number;
}

export interface ToShip {
  id: string;
  name: string;
  created_at: string;
  age_days: number;
  late: boolean;
  total: number;
  status: string;
  paid: string;
  items: string[];
}

export interface Product {
  product_id: string;
  variant_id: string;
  name: string;
  status: string;
  sku: string;
  price: number;
  cost: number | null;
  margin: number | null;
  margin_pct: number | null;
  stock: number | null;
  tracked: boolean;
}

export interface Overview {
  store: { shop: string; shop_name: string; currency: string; timezone: string; low_stock_threshold: number };
  today: Sales;
  week: Sales;
  selected: Sales;
  to_ship: ToShip[];
  returns: { id: string; name: string; status: string }[];
  low_stock: Product[];
}

export type Period = 'today' | 'yesterday' | 'week' | 'month';

export interface EditableField {
  name: string;
  label: string;
  type: 'money' | 'number' | 'integer' | 'text';
  minimum: number | null;
  maximum: number | null;
}

export interface Approval {
  id: string;
  module: string;
  kind: string;
  title: string;
  details: string;
  params?: Record<string, unknown>;
  status: 'pending' | 'postponed' | 'running' | 'done' | 'failed' | 'rejected' | 'expired';
  created_at: number;
  decided_at: number | null;
  result: string;
  reason?: string;
  outcome?: string;
  risks?: string;
  cost?: string;
  reversible?: boolean;
  undo?: string;
  postponed_until?: number | null;
  /** Changes the owner made before deciding, oldest first. */
  edits?: { at: number; notes: string[] }[];
  editable?: EditableField[];
  workspace?: string;
  workspace_name?: string;
}

export interface Workspace {
  id: string;
  name: string;
  kind: 'personal' | 'business';
  created_at: number;
  private: boolean;
  active: boolean;
  modules_on: string[];
  pending: number;
  keys_kept_in: string;
}

export interface WorkspaceList {
  workspaces: Workspace[];
  active: string;
}

export type Priority = 'critical' | 'high' | 'medium' | 'info' | 'daily' | 'weekly' | 'off';

export interface NotificationItem {
  id: string;
  title: string;
  body: string;
  link: string;
  kind?: string;
  category: string;
  priority: Priority;
  at: string;
  read: boolean;
  workspace_name?: string;
}

export interface NotificationSettings {
  quiet: { enabled: boolean; start: string; end: string };
  daily_cap: number;
  categories: { id: string; label: string; module: string; default: Priority; priority: Priority }[];
}

export type IntegrationStatus =
  | 'connected' | 'configured' | 'limited' | 'auth_required' | 'disconnected' | 'error' | 'config_required' | 'planned';

export interface Integration {
  id: string;
  name: string;
  category: string;
  scope: 'personal' | 'business' | 'any';
  reads: string;
  writes: string;
  auth: string;
  cost: string;
  notes: string;
  phase: string;
  status: IntegrationStatus;
  message: string;
  checked_at?: number;
  last_ok?: number | null;
  calls?: number;
  failures?: number;
  account?: string;
  other_workspace?: boolean;
  off?: boolean;
  /** For services with background checks: who checks them. */
  watched?: '24/7' | 'pc';
}

export interface Alert {
  id: string;
  title: string;
  body: string;
  link: string;
  /** 'briefing': the daily briefing, shown for longer. */
  kind?: string;
}

export interface MarketsStatus {
  enabled: boolean;
  has_stock_key: boolean;
  has_history_key: boolean;
  move_alert: number;
  /** Which watchlist news pops up: confirmed only, reported too, or none. */
  news_alert?: 'confirmed' | 'reported' | 'off';
}

export type AssetKind = 'stock' | 'crypto' | 'fx';
/** What can be typed when adding: index and commodity map to a fund that tracks them. */
export type AddKind = AssetKind | 'index' | 'commodity' | 'etf';

export interface Quote {
  symbol: string;
  kind: AssetKind;
  name: string;
  price: number | null;
  change_day: number | null;
  change_7d: number | null;
  change_30d: number | null;
  /** About a week of prices, oldest first (crypto only). */
  spark: number[];
  error: string;
  rank?: number | null;
  /** For an index or commodity followed through a fund: what the fund tracks. */
  tracks?: string;
}

export interface PriceRule {
  id: string;
  symbol: string;
  kind: AssetKind;
  name: string;
  direction: 'above' | 'below';
  price: number;
}

export interface Research {
  symbol: string;
  kind: AssetKind;
  name: string;
  about: string;
  categories: string[];
  homepage: string;
  started: string | null;
  facts: Record<string, number | null>;
  news: NewsItem[];
  analysts: { period: string; strong_buy: number; buy: number; hold: number; sell: number; strong_sell: number } | null;
  next_earnings: string | null;
  note: string;
}

export type NewsLabel = 'confirmed' | 'reported' | 'unconfirmed' | 'opinion';

export interface NewsItem {
  headline: string;
  source: string;
  url: string;
  date: string;
  label?: NewsLabel;
  label_text?: string;
  why?: string;
}

export interface Level {
  price: number;
  touches: number;
}

export interface TechSummary {
  price: number | null;
  sma50: number | null;
  sma200: number | null;
  above_sma50: boolean | null;
  above_sma200: boolean | null;
  golden_cross: boolean | null;
  rsi14: number | null;
  rsi_zone: string | null;
  macd: number | null;
  macd_signal: number | null;
  macd_above_signal: boolean | null;
  volatility30: number | null;
  atr14: number | null;
  max_drawdown_1y: number | null;
  high_1y: number | null;
  low_1y: number | null;
  change_1m: number | null;
  change_3m: number | null;
  change_1y: number | null;
  support: Level[];
  resistance: Level[];
}

type Num = (number | null)[];

export interface Technicals {
  symbol: string;
  kind: AssetKind;
  name: string;
  tracks: string;
  source: string;
  as_of: string | null;
  has_ohlc: boolean;
  summary: TechSummary;
  series: {
    dates: string[];
    open: Num;
    high: Num;
    low: Num;
    close: number[];
    volume: Num;
    sma50: Num;
    sma200: Num;
    ema20: Num;
    rsi: Num;
    macd: Num;
    macd_signal: Num;
    macd_hist: Num;
  };
  note: string;
}

export interface FiledFrom {
  form?: string;
  filed?: string;
  end?: string;
  concept?: string;
}

export interface FiscalYear {
  year_end: string;
  revenue?: number | null;
  net_income?: number | null;
  operating_income?: number | null;
  eps_diluted?: number | null;
  operating_cash_flow?: number | null;
  capex?: number | null;
  free_cash_flow?: number | null;
  interest_income?: number | null;
  sources: Record<string, FiledFrom>;
}

export interface Filing {
  form: string;
  filed: string;
  period: string;
  items: string;
  url: string;
}

export type Fundamentals =
  | { symbol: string; available: false; message: string }
  | {
      symbol: string;
      available: true;
      cik: string;
      company: { name: string; sic: string; industry: string; fiscal_year_end: string; exchanges: string[] };
      years: FiscalYear[];
      balance: Record<string, number | null> & { sources: Record<string, FiledFrom> };
      shares: { value: number; source: FiledFrom } | null;
      price: number | null;
      market_cap: number | null;
      ratios: Record<string, number | null>;
      filings: Filing[];
      source: string;
      fetched: string;
    };

export type ScreenResult = 'pass' | 'fail' | "can't tell" | 'not used';

export interface ScreenSettings {
  enabled: boolean;
  standard: string;
  exclude: string[];
  divide_by: 'market_cap' | 'assets';
  debt: number | null;
  cash: number | null;
  receivables: number | null;
  impure_income: number | null;
}

export interface Screen {
  symbol: string;
  overall: 'pass' | 'fail' | "can't tell" | 'not screened';
  tests: { name: string; result: ScreenResult; value: number | string | null; limit: number | null; how: string }[];
  settings: ScreenSettings;
  note: string;
  as_of?: string | null;
  source?: string;
}

export interface ResearchSettings {
  sec_contact: string;
  screening: ScreenSettings;
  standards: Record<string, { name: string; about: string }>;
  exclusions: Record<string, string>;
}

export interface ReportFact {
  fact: string;
  value: string | number | boolean;
  source: string;
  date: string | null;
}

export interface Report {
  symbol: string;
  kind: AssetKind;
  name: string;
  made: string;
  facts: ReportFact[];
  gaps: string[];
  sources: { name: string; date: string | null }[];
  narrative: { thesis: string; bull: string[]; neutral: string[]; bear: string[]; risks: string[]; uncertainty: string } | null;
  /** Numbers in the writing that aren't in the facts. */
  problems: { text: string; why: string }[];
  note: string;
  message?: string;
}

export interface HoldingRow {
  id: string;
  symbol: string;
  kind: AssetKind;
  name: string;
  quantity: number;
  cost: number | null;
  price: number | null;
  change_day: number | null;
  value: number | null;
  basis: number | null;
  gain: number | null;
  gain_pct: number | null;
  weight: number | null;
  error: string;
}

export interface Portfolio {
  rows: HoldingRow[];
  total: number | null;
  missing: string[];
  gain: number | null;
  basis: number | null;
  concentration: string[];
  by_kind: Record<string, number>;
  note: string;
}

export interface Watchlist {
  items: Quote[];
  rules: PriceRule[];
}

export interface ConnectDetails {
  shop: string;
  client_id?: string;
  client_secret?: string;
  access_token?: string;
}

export interface StoreEntry {
  key: string;
  shop: string;
  shop_name: string;
  currency: string;
  connected: boolean;
}

export interface Profit {
  store: string;
  key: string;
  period: string;
  from: string;
  to: string;
  orders: number;
  item_sales: number;
  refunds: number;
  cost_of_items: number;
  fees: number;
  ad_spend: number;
  net_profit: number;
  margin_pct: number | null;
  incomplete: string[];
  currency: string;
}

export interface CompareRow extends Partial<Profit> {
  store: string;
  key: string;
  error?: string;
  previous?: Profit;
  sales_change_pct?: number | null;
  orders_change_pct?: number | null;
  net_change_pct?: number | null;
}

export interface Comparison {
  period: string;
  stores: CompareRow[];
  total: { item_sales: number; refunds: number; cost_of_items: number; fees: number; ad_spend: number; net_profit: number; orders: number; incomplete: boolean } | null;
  mixed_currencies: boolean;
}

export interface Opportunities {
  store: string;
  rising: { product: string; last_14_days: number; previous_14_days: number; why: string }[];
  falling: { product: string; last_14_days: number; previous_14_days: number; why: string }[];
  low_margin: { product: string; margin_pct: number; why: string }[];
  bundles: { products: [string, string]; orders_together: number; why: string }[];
  multipacks: { product: string; average_quantity: number; why: string }[];
  based_on: string;
}

export interface AdEntry {
  id: string;
  store: string;
  store_name?: string;
  platform: string;
  start: string;
  end: string;
  amount: number;
}

export interface BackgroundJob {
  id: string;
  label: string;
  what: string;
  module: string | null;
  enabled: boolean;
  every: number;
  cap: number;
  default_every: number;
  default_cap: number;
  relevant: boolean;
  runs_today: number;
  last: { at?: number; ok?: boolean; error?: string; took_ms?: number; found?: number };
  next_at: number | null;
  capped: boolean;
}

export interface PushSettings {
  enabled: boolean;
  server: string;
  detail: 'short' | 'full';
  when: 'away' | 'always';
  topic: string;
  subscribe_url: string;
  has_token: boolean;
  last_sent: string;
}

export interface WorkerModule { id: string; name: string; on: boolean; moved: boolean; needs_yes: boolean }

export interface WorkerStatus {
  configured: boolean;
  url: string;
  chosen: Record<string, string[]>;
  health_ok: boolean;
  last_sync: number | null;
  last_contact: number | null;
  last_pull: string | null;
  reachable: boolean;
  error: string;
  remote: { version: number; running: boolean; workspaces: { id: string; name: string; modules: string[] }[]; push: { enabled: boolean; last_sent: string } } | null;
  eligible: { id: string; name: string; modules: WorkerModule[] }[];
  pending_sync: boolean;
}

export interface Background {
  running: boolean;
  where: 'pc' | 'worker';
  tick_seconds: number;
  app_seen_at: number | null;
  away: boolean;
  jobs: BackgroundJob[];
  push: PushSettings;
  worker: WorkerStatus;
}

export const backgroundApi = {
  get: () => call<Background>('/background'),
  job: (id: string, body: Partial<{ enabled: boolean; every: number; cap: number }>) =>
    call<BackgroundJob>(`/background/jobs/${encodeURIComponent(id)}`, 'PUT', body),
  runJob: (id: string) => call<BackgroundJob>(`/background/jobs/${encodeURIComponent(id)}/run`, 'POST'),
  push: (body: Partial<{ enabled: boolean; server: string; detail: string; when: string; token: string; new_topic: boolean }>) =>
    call<PushSettings>('/background/push', 'PUT', body),
  testPush: () => call<PushSettings>('/background/push/test', 'POST'),
  link: (url: string, code: string) => call<WorkerStatus>('/background/worker', 'PUT', { url, code }),
  unlink: () => call<WorkerStatus>('/background/worker', 'DELETE'),
  choose: (chosen: Record<string, string[]>, health_ok: boolean) =>
    call<WorkerStatus>('/background/worker/choose', 'PUT', { chosen, health_ok }),
  sync: () => call<WorkerStatus>('/background/worker/sync', 'POST'),
  pull: () => call<{ added: number }>('/background/worker/pull', 'POST'),
};

const q = (store: string) => (store ? `&store=${encodeURIComponent(store)}` : '');

export const modulesApi = {
  list: () => call<{ modules: ModuleEntry[] }>('/modules'),
  toggle: (id: string, enabled: boolean) => call<{ modules: ModuleEntry[] }>(`/modules/${id}`, 'PUT', { enabled }),
  storeStatus: () => call<StoreStatus>('/store/status'),
  connect: (d: ConnectDetails) => call<StoreStatus>('/store/connect', 'POST', d),
  disconnect: () => call<StoreStatus>('/store/disconnect', 'POST'),
  storeSettings: (low_stock_threshold: number) => call<StoreStatus>('/store/settings', 'PUT', { low_stock_threshold }),
  overview: (period: Period, store = '') => call<Overview>(`/store/overview?period=${period}${q(store)}`),
  products: (search = '', store = '') => call<{ products: Product[] }>(`/store/products?search=${encodeURIComponent(search)}${q(store)}`),
  stores: () => call<{ stores: StoreEntry[]; max: number }>('/store/stores'),
  addStore: (d: ConnectDetails) => call<{ stores: StoreEntry[] }>('/store/stores', 'POST', d),
  removeStore: (key: string) => call<{ stores: StoreEntry[] }>(`/store/stores/${encodeURIComponent(key)}`, 'DELETE'),
  profit: (period: 'week' | 'month', store = '') => call<Profit>(`/store/profit?period=${period}${q(store)}`),
  compare: (period: 'week' | 'month') => call<Comparison>(`/store/compare?period=${period}`),
  opportunities: (store = '') => call<Opportunities>(`/store/opportunities${store ? `?store=${encodeURIComponent(store)}` : ''}`),
  payouts: (store = '') => call<{ available: boolean; message?: string; payouts?: { date: string; status: string; amount: number; currency: string }[] }>(`/store/payouts${store ? `?store=${encodeURIComponent(store)}` : ''}`),
  adSpend: () => call<{ entries: AdEntry[]; platforms: string[] }>('/store/ad-spend'),
  addAdSpend: (e: Omit<AdEntry, 'id' | 'store_name'>) => call<{ entries: AdEntry[] }>('/store/ad-spend', 'POST', e),
  deleteAdSpend: (id: string) => call<{ entries: AdEntry[] }>(`/store/ad-spend/${encodeURIComponent(id)}`, 'DELETE'),
  refresh: () => call<{ ok: boolean }>('/store/refresh', 'POST'),
  approvals: () => call<{ items: Approval[]; pending: number }>('/approvals'),
  approve: (id: string) => call<Approval>(`/approvals/${id}/approve`, 'POST'),
  reject: (id: string) => call<Approval>(`/approvals/${id}/reject`, 'POST'),
  briefing: () => call<{ text: string }>('/briefing'),
  briefingTime: () => call<{ time: string }>('/briefing/schedule'),
  setBriefingTime: (time: string) => call<{ time: string }>('/briefing/schedule', 'PUT', { time }),
  marketsStatus: () => call<MarketsStatus>('/markets/status'),
  setStockKey: (key: string) => call<MarketsStatus>('/markets/key', 'PUT', { key }),
  watchlist: () => call<Watchlist>('/markets/watchlist'),
  watch: (symbol: string, kind: AddKind | '' = '') => call<Watchlist & { added: Quote }>('/markets/watchlist', 'POST', { symbol, kind }),
  unwatch: (symbol: string) => call<Watchlist>(`/markets/watchlist/${encodeURIComponent(symbol)}`, 'DELETE'),
  research: (symbol: string) => call<Research>(`/markets/research/${encodeURIComponent(symbol)}`),
  addRule: (symbol: string, direction: 'above' | 'below', price: number) => call<{ rules: PriceRule[] }>('/markets/rules', 'POST', { symbol, direction, price }),
  removeRule: (id: string) => call<{ rules: PriceRule[] }>(`/markets/rules/${id}`, 'DELETE'),
  marketsSettings: (body: { move_alert?: number; news_alert?: 'confirmed' | 'reported' | 'off' }) =>
    call<MarketsStatus>('/markets/settings', 'PUT', body),
  setHistoryKey: (key: string) => call<MarketsStatus>('/markets/history-key', 'PUT', { key }),
  researchSettings: () => call<ResearchSettings>('/markets/research-settings'),
  setResearchSettings: (body: { sec_contact?: string; screening?: Partial<ScreenSettings> }) =>
    call<ResearchSettings>('/markets/research-settings', 'PUT', body),
  technicals: (symbol: string, days = 400) => call<Technicals>(`/markets/technicals?symbol=${encodeURIComponent(symbol)}&days=${days}`),
  fundamentals: (symbol: string) => call<Fundamentals>(`/markets/fundamentals?symbol=${encodeURIComponent(symbol)}`),
  screen: (symbol: string) => call<Screen>(`/markets/screen?symbol=${encodeURIComponent(symbol)}`),
  report: (symbol: string, fresh = false) => call<Report>(`/markets/report?symbol=${encodeURIComponent(symbol)}&fresh=${fresh}`, 'POST'),
  portfolio: () => call<Portfolio>('/markets/portfolio'),
  addHolding: (symbol: string, quantity: number, cost: number | null, kind = '') =>
    call<Portfolio>('/markets/holdings', 'POST', { symbol, quantity, cost, kind }),
  importHoldings: (csv: string) => call<Portfolio & { added: number; problems: string[] }>('/markets/holdings/import', 'POST', { csv }),
  removeHolding: (id: string) => call<Portfolio>(`/markets/holdings/${encodeURIComponent(id)}`, 'DELETE'),
  alerts: (onlyNew: boolean, visible = true) => call<{ alerts: Alert[] }>(`/alerts?only_new=${onlyNew}&visible=${visible}`),
  modify: (id: string, changes: Record<string, string | number>) => call<Approval>(`/approvals/${id}/modify`, 'POST', { changes }),
  postpone: (id: string, until: number) => call<Approval>(`/approvals/${id}/postpone`, 'POST', { until }),
  workspaces: () => call<WorkspaceList>('/workspaces'),
  createWorkspace: (name: string, template = '') =>
    call<WorkspaceList & { created: Workspace }>('/workspaces', 'POST', template ? { name, template } : { name }),
  renameWorkspace: (id: string, name: string) => call<WorkspaceList>(`/workspaces/${id}`, 'PUT', { name }),
  deleteWorkspace: (id: string) => call<WorkspaceList>(`/workspaces/${id}`, 'DELETE'),
  switchWorkspace: (id: string) => call<WorkspaceList>('/workspaces-active', 'PUT', { id }),
  notifications: () => call<{ items: NotificationItem[]; unread: number; quiet_now: boolean }>('/notifications'),
  markRead: (ids?: string[]) => call<{ unread: number }>('/notifications/read', 'POST', ids ? { ids } : {}),
  notificationSettings: () => call<NotificationSettings>('/notifications/settings'),
  saveNotificationSettings: (s: Partial<{ quiet: NotificationSettings['quiet']; daily_cap: number; categories: Record<string, Priority> }>) =>
    call<NotificationSettings>('/notifications/settings', 'PUT', s),
  integrations: () => call<{ workspace: { id: string; name: string; kind: string }; monitoring: string; items: Integration[] }>('/integrations'),
  checkIntegration: (id: string) => call<Integration>(`/integrations/${id}/check`, 'POST'),
};

// -- Workforce (Phase H) ------------------------------------------------------

export interface AgentPerformance {
  days: number;
  tool_calls: number;
  tool_failures: number;
  tasks: number;
  tasks_failed: number;
  proposals: number;
  approved: number;
  rejected: number;
  waiting: number;
  approval_rate: number | null;
  spent_usd: number;
  last_active: number | null;
}

export interface AgentEntry {
  at: number;
  agent: string;
  kind: 'tool' | 'task';
  tool?: string;
  ok?: boolean;
  error?: string;
  ms?: number;
  via?: 'chat' | 'delegated';
  task?: string;
  report?: string;
  tools?: string[];
  turns?: number;
  cost?: number;
}

export interface Agent {
  id: string;
  default_name: string;
  title: string;
  module: string | null;
  duties: string[];
  permissions: { alone: string[]; asks: string[]; never: string[] };
  name: string;
  note: string;
  color: string;
  monthly_usd: number;
  delegation: boolean;
  state: 'working' | 'needs_setup' | 'off';
  tools: { name: string; description: string }[];
  performance: AgentPerformance;
  recent: AgentEntry[];
}

export interface Workforce {
  workspace: { id: string; name: string; kind: string };
  agents: Agent[];
  colors: string[];
}

export interface AgentReport {
  agent: string;
  name: string;
  ok: boolean;
  report: string;
  error: string;
  tools: string[];
  turns: number;
  cost: number;
  at: number;
}

export interface WorkspaceTemplate {
  id: string;
  name: string;
  summary: string;
  modules: string[];
  notes: Record<string, string>;
}

export const workforceApi = {
  get: () => call<Workforce>('/workforce'),
  update: (id: string, body: Partial<{ name: string; note: string; color: string; monthly_usd: number; delegation: boolean }>) =>
    call<Record<string, unknown>>(`/workforce/${encodeURIComponent(id)}`, 'PUT', body),
  task: (id: string, task: string) => call<AgentReport>(`/workforce/${encodeURIComponent(id)}/task`, 'POST', { task }),
  templates: () => call<{ templates: WorkspaceTemplate[] }>('/workspace-templates'),
};
