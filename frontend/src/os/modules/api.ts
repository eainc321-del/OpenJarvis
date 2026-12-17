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
  move_alert: number;
}

export type AssetKind = 'stock' | 'crypto';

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
  news: { headline: string; source: string; url: string; date: string }[];
  analysts: { period: string; strong_buy: number; buy: number; hold: number; sell: number; strong_sell: number } | null;
  next_earnings: string | null;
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

export const modulesApi = {
  list: () => call<{ modules: ModuleEntry[] }>('/modules'),
  toggle: (id: string, enabled: boolean) => call<{ modules: ModuleEntry[] }>(`/modules/${id}`, 'PUT', { enabled }),
  storeStatus: () => call<StoreStatus>('/store/status'),
  connect: (d: ConnectDetails) => call<StoreStatus>('/store/connect', 'POST', d),
  disconnect: () => call<StoreStatus>('/store/disconnect', 'POST'),
  storeSettings: (low_stock_threshold: number) => call<StoreStatus>('/store/settings', 'PUT', { low_stock_threshold }),
  overview: (period: Period) => call<Overview>(`/store/overview?period=${period}`),
  products: (search = '') => call<{ products: Product[] }>(`/store/products?search=${encodeURIComponent(search)}`),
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
  watch: (symbol: string, kind: AssetKind | '' = '') => call<Watchlist & { added: Quote }>('/markets/watchlist', 'POST', { symbol, kind }),
  unwatch: (symbol: string) => call<Watchlist>(`/markets/watchlist/${encodeURIComponent(symbol)}`, 'DELETE'),
  research: (symbol: string) => call<Research>(`/markets/research/${encodeURIComponent(symbol)}`),
  addRule: (symbol: string, direction: 'above' | 'below', price: number) => call<{ rules: PriceRule[] }>('/markets/rules', 'POST', { symbol, direction, price }),
  removeRule: (id: string) => call<{ rules: PriceRule[] }>(`/markets/rules/${id}`, 'DELETE'),
  marketsSettings: (move_alert: number) => call<MarketsStatus>('/markets/settings', 'PUT', { move_alert }),
  alerts: (onlyNew: boolean) => call<{ alerts: Alert[] }>(`/alerts?only_new=${onlyNew}`),
  modify: (id: string, changes: Record<string, string | number>) => call<Approval>(`/approvals/${id}/modify`, 'POST', { changes }),
  postpone: (id: string, until: number) => call<Approval>(`/approvals/${id}/postpone`, 'POST', { until }),
  workspaces: () => call<WorkspaceList>('/workspaces'),
  createWorkspace: (name: string) => call<WorkspaceList & { created: Workspace }>('/workspaces', 'POST', { name }),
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
