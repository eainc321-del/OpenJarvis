// jarvis-os: modules, the Store and the approvals inbox (/v1/personal/...).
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

export interface Approval {
  id: string;
  module: string;
  kind: string;
  title: string;
  details: string;
  status: 'pending' | 'running' | 'done' | 'failed' | 'rejected' | 'expired';
  created_at: number;
  decided_at: number | null;
  result: string;
}

export interface Alert {
  id: string;
  title: string;
  body: string;
  link: string;
  /** 'briefing': the daily briefing, shown for longer. */
  kind?: string;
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
  alerts: (onlyNew: boolean) => call<{ alerts: Alert[] }>(`/alerts?only_new=${onlyNew}`),
};
