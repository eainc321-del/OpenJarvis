// jarvis-os: Operations (ADR 0017) at /v1/personal/ops: a business's own system,
// read through its read-only ALFRED API (jarvis/OPS_API.md). Read-only.
import { personalCall as call } from '../personal/api';

export interface OpsSettings {
  base_url: string;
  name: string;
  owed_days: number;
  inquiry_hours: number;
  confirm_after: string;
  big_owed: number;
}

export interface OpsStatus {
  enabled: boolean;
  /** False in the Personal workspace: Operations is for business workspaces. */
  available: boolean;
  connected: boolean;
  base_url?: string;
  name?: string;
  settings?: OpsSettings;
  checked_at?: number | null;
  error?: string;
  refused?: boolean;
  check_every_minutes?: number;
}

export interface Run {
  date: string;
  driver?: string;
  slot?: string;
  orders: string[];
  confirmed?: boolean;
  delivered?: boolean;
}

export interface StockItem {
  yard: string;
  style: string;
  count: number;
  depotCount?: number | null;
  depotReportedAt?: string | null;
  difference?: number | null;
  oversold?: boolean;
}

export interface OwedItem {
  order: string;
  owedCents: number;
  deliveredAt?: string | null;
  daysSinceDelivery?: number | null;
  invoiceId?: string | null;
  invoiceStatus?: string | null;
  invoiceTotalCents?: number | null;
  orderTotalCents?: number | null;
  mismatch?: boolean;
}

export interface OpsOverview {
  name: string;
  checked_at: number;
  currency: string;
  summary: {
    orders?: { today: number; thisWeek: number };
    deliveries?: { today: number; tomorrow: number };
    inquiriesUnanswered?: number;
    alertsOpen?: number;
    stockByYard?: { yard: string; available: number }[];
    owedCents?: number | null;
  } | null;
  today: { date: string | null; runs: Run[]; available: boolean };
  tomorrow: { date: string | null; runs: Run[]; available: boolean };
  past_due: Run[];
  stock: StockItem[];
  oversold: StockItem[];
  pipeline: { style: string; quantity: number; eta?: string; stage?: string; mode?: string }[];
  inquiries: { id: string; channel?: string; receivedAt?: string; answered?: boolean; waiting_hours: number | null }[];
  alerts: { id: string; type?: string; severity?: string; createdAt?: string; order?: string | null; message?: string }[];
  owed: { items: OwedItem[]; total_cents: number; overdue: OwedItem[] } | null;
  missing: Record<string, string>;
  error: string;
}

export const opsApi = {
  status: () => call<OpsStatus>('/ops/status'),
  connect: (base_url: string, token: string, name: string) => call<OpsStatus>('/ops/connect', 'POST', { base_url, token, name }),
  disconnect: () => call<OpsStatus>('/ops/disconnect', 'POST'),
  saveSettings: (s: Partial<Omit<OpsSettings, 'base_url'>>) => call<OpsStatus>('/ops/settings', 'PUT', s),
  overview: (fresh = false) => call<OpsOverview>(`/ops/overview?fresh=${fresh}`),
};

/** Cents to money text, like the backend's: "$5,250", "$12.50". */
export function cents(n: number | null | undefined, currency = ''): string {
  if (n === null || n === undefined) return '—';
  const v = n / 100;
  const text = v.toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: v % 1 ? 2 : 0,
    maximumFractionDigits: 2,
  });
  return currency && currency !== 'USD' ? `${text} ${currency}` : text;
}

export function hoursText(h: number | null | undefined): string {
  if (h === null || h === undefined) return '';
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
  if (h < 48) return `${Math.round(h)} h`;
  return `${Math.round(h / 24)} days`;
}
