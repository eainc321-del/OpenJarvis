// jarvis-os: the email assistant (ADR 0016) at /v1/personal/email.
// Mail is read read-only; replies are sent only after the owner approves.
import { personalCall as call } from '../personal/api';

export type Category = 'urgent' | 'complaint' | 'refund' | 'delivery' | 'supplier' | 'partnership' | 'suspicious' | 'other';
export const CATEGORIES: Category[] = ['urgent', 'complaint', 'refund', 'delivery', 'supplier', 'partnership', 'suspicious', 'other'];
/** Replies in these categories always wait for approval, whatever the level. */
export const ALWAYS_ASK: Category[] = ['urgent', 'complaint', 'refund', 'partnership', 'suspicious'];
export type ThreadStatus = 'waiting' | 'answered' | 'done' | 'info' | 'flagged' | 'sent';
export type Provider = 'gmail' | 'microsoft' | 'icloud' | 'zoho' | 'other';

export interface EmailSettings {
  provider: Provider | '';
  address: string;
  sync_days: number;
  levels: Record<Category, number>;
  due_hours: Record<Category, number>;
  signature: string;
  brand_voice: string;
  policies: string;
  suppliers: string[];
  rules: Record<string, Category>;
  aliases: string[];
  auto_daily: number;
}

export interface EmailStatus {
  enabled: boolean;
  connected: boolean;
  provider: Provider | '';
  provider_name: string;
  address: string;
  last_sync: number | null;
  error: string;
  presets: Record<Provider, { name: string; help: string }>;
  /** False: no AI model is set up, so drafts and summaries can't be written. */
  writer: boolean;
  stores: number;
  settings: EmailSettings;
  levels: Record<string, string>;
}

export interface ThreadItem {
  id: string;
  subject: string;
  counterpart: string;
  name: string;
  first_ts: number;
  last_ts: number;
  last_in_ts: number | null;
  count: number;
  category: Category;
  category_label: string;
  urgent: boolean;
  reasons: string[];
  status: ThreadStatus;
  overdue: boolean;
  due_at: number | null;
  snippet: string;
  language: string;
  orders: string[];
  has_draft: boolean;
  awaiting_approval: boolean;
  level: number;
}

export interface Inbox {
  items: ThreadItem[];
  counts: Record<Category, number>;
  waiting: number;
  overdue: number;
  labels: Record<Category, string>;
}

export interface MessageView {
  key: string;
  from: string;
  from_name: string;
  to: string[];
  ts: number;
  subject: string;
  text: string;
  new_text: string;
  mine: boolean;
  attachments: { name: string; type?: string; size?: number }[];
}

export interface Problem {
  text: string;
  why: string;
}

export interface Draft {
  body: string;
  check: { ok: boolean; problems: Problem[] };
  source: 'alfred' | 'owner';
  at: number;
  sha: string;
}

export interface ThreadView extends ThreadItem {
  warnings: string[];
  messages: MessageView[];
  summary: string | null;
  draft: Draft | null;
  language_name: string;
}

export interface Tracking {
  number: string;
  company: string;
  url: string;
}

export interface MatchedOrder {
  id: string;
  name: string;
  store: string;
  matched_by: string;
  created_at: string;
  total: number;
  total_text: string;
  financial: string;
  fulfillment: string;
  items: string[];
  shipments: { status: string; shipped: string; in_transit: string; delivered: string; estimated: string; tracking: Tracking[] }[];
  tracking: Tracking[];
  facts: string;
}

export interface Money {
  amount: number;
  currency: string;
}

export interface SupplierQuote {
  id: string;
  thread_id: string;
  supplier: string;
  email: string;
  product: string;
  ts: number;
  unit_price: Money | null;
  moq: number | null;
  lead_time: string;
  shipping: Money | null;
  edited: boolean;
  landed: number | null;
  best: boolean;
}

export interface ConnectDetails {
  provider: Provider;
  address: string;
  password: string;
  imap_host?: string;
  imap_port?: number;
  smtp_host?: string;
  smtp_port?: number;
}

const t = (id: string) => `/email/threads/${encodeURIComponent(id)}`;

export const emailApi = {
  status: () => call<EmailStatus>('/email/status'),
  connect: (d: ConnectDetails) => call<EmailStatus>('/email/connect', 'POST', d),
  disconnect: () => call<EmailStatus>('/email/disconnect', 'POST'),
  erase: () => call<EmailStatus>('/email/erase', 'POST', { confirm: 'ERASE' }),
  saveSettings: (s: Partial<Omit<EmailSettings, 'provider' | 'address' | 'rules'>>) => call<EmailStatus>('/email/settings', 'PUT', s),
  sync: () => call<{ new: number; error?: string }>('/email/sync', 'POST'),
  inbox: (category = '', status = '') =>
    call<Inbox>(`/email/inbox?category=${encodeURIComponent(category)}&status=${encodeURIComponent(status)}`),
  thread: (id: string) => call<ThreadView>(t(id)),
  setCategory: (id: string, category: Category, remember = true) => call<ThreadView>(`${t(id)}/category`, 'POST', { category, remember }),
  done: (id: string, done = true) => call<ThreadView>(`${t(id)}/done`, 'POST', { done }),
  summary: (id: string) => call<{ summary: string }>(`${t(id)}/summary`, 'POST'),
  orders: (id: string) => call<{ orders: MatchedOrder[]; notes: string[] }>(`${t(id)}/orders`),
  draft: (id: string, note = '') => call<Draft>(`${t(id)}/draft`, 'POST', { note }),
  saveDraft: (id: string, body: string) => call<Draft>(`${t(id)}/draft`, 'PUT', { body }),
  propose: (id: string, body?: string) => call<{ id: string; status: string }>(`${t(id)}/propose`, 'POST', body === undefined ? {} : { body }),
  quotes: () => call<{ groups: { product: string; quotes: SupplierQuote[] }[] }>('/email/quotes'),
  updateQuote: (id: string, changes: Partial<{ unit_price: number; moq: number; lead_time: string; shipping: number; product: string; supplier: string; hidden: boolean }>) =>
    call<SupplierQuote>(`/email/quotes/${encodeURIComponent(id)}`, 'PATCH', changes),
};

/** Split a draft into plain and flagged pieces, so problems can be highlighted in place. */
export function markProblems(body: string, problems: Problem[]): { text: string; why?: string }[] {
  const spans: { start: number; end: number; why: string }[] = [];
  for (const p of problems) {
    if (!p.text) continue;
    // A bare number is matched as a whole number, not inside another one.
    const esc = p.text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const rx = /^[\d.,]+$/.test(p.text) ? new RegExp(`(?<![\\d.,])${esc}(?![\\d])`, 'g') : new RegExp(esc, 'gi');
    for (const m of body.matchAll(rx)) {
      const start = m.index ?? 0;
      const end = start + m[0].length;
      if (!spans.some((s) => start < s.end && end > s.start)) spans.push({ start, end, why: p.why });
    }
  }
  spans.sort((a, b) => a.start - b.start);
  const out: { text: string; why?: string }[] = [];
  let at = 0;
  for (const s of spans) {
    if (s.start > at) out.push({ text: body.slice(at, s.start) });
    out.push({ text: body.slice(s.start, s.end), why: s.why });
    at = s.end;
  }
  if (at < body.length) out.push({ text: body.slice(at) });
  return out;
}

export function ago(ts: number | null | undefined, now = Date.now() / 1000): string {
  if (!ts) return '';
  const s = Math.max(0, now - ts);
  if (s < 90) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  const d = Math.round(s / 86400);
  return `${d} day${d === 1 ? '' : 's'} ago`;
}

export function dueText(item: Pick<ThreadItem, 'due_at' | 'overdue' | 'status'>, now = Date.now() / 1000): string {
  if (item.status !== 'waiting' || !item.due_at) return '';
  const h = (item.due_at - now) / 3600;
  if (item.overdue || h <= 0) {
    const late = Math.max(1, Math.round(-h));
    return late >= 48 ? `Overdue by ${Math.round(late / 24)} days` : `Overdue by ${late} h`;
  }
  return h >= 48 ? `Reply within ${Math.round(h / 24)} days` : `Reply within ${Math.max(1, Math.round(h))} h`;
}
