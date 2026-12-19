// jarvis-os: WhatsApp (ADR 0019) at /v1/personal/whatsapp. Chats come only from
// WhatsApp's own "Export chat"; ALFRED never connects to WhatsApp or sends.
import { personalCall as call } from '../personal/api';

export type ChatKind = 'partner' | 'supplier' | 'customer' | 'other';
export const CHAT_KINDS: { id: ChatKind; label: string }[] = [
  { id: 'partner', label: 'Partner' },
  { id: 'supplier', label: 'Supplier' },
  { id: 'customer', label: 'Customer' },
  { id: 'other', label: 'Other' },
];

export interface WaStatus {
  enabled: boolean;
  chats: number;
  writer: boolean;
  my_names: string[];
  date_order: 'dmy' | 'mdy' | 'ymd';
}

export interface Chat {
  id: string;
  title: string;
  kind: ChatKind;
  me: string | null;
  participants: string[];
  count: number;
  first: string | null;
  last: string | null;
  dates_guessed: boolean;
  date_order: string;
  product: string;
  imported: { at: string; file: string; new: number }[];
  read_upto: number;
  read_at: string | null;
  unread: number;
}

export interface Message {
  n: number;
  ts: string;
  sender: string;
  text: string;
  media: string;
  system: boolean;
  deleted: boolean;
  edited: boolean;
}

export type ItemKind = 'decision' | 'commitment' | 'disagreement' | 'question' | 'deadline' | 'quote';

export interface Money {
  amount: number;
  currency: string;
  per_unit?: boolean;
}

export interface Item {
  kind: ItemKind;
  label: string;
  n: number[];
  who: string;
  ts: string;
  quote: string;
  text?: string;
  due?: string | null;
  said?: string;
  waiting_on?: 'you' | 'them';
  source: 'rule' | 'ai';
  mine: boolean;
  unit_price?: Money;
  moq?: number;
  lead_time?: string;
  shipping?: Money;
  chat?: string;
  chat_id?: string;
}

export interface Items {
  chat: Chat;
  items: Item[];
  dropped: number;
  needs_me: boolean;
  can_read: boolean;
}

export interface QuoteRow {
  id: string;
  channel: 'WhatsApp' | 'Email';
  supplier: string;
  product: string;
  ts: string;
  unit_price?: Money | null;
  moq?: number | null;
  lead_time?: string | null;
  shipping?: Money | null;
  landed: number | null;
  cash_for_moq: number | null;
  currency?: string | null;
  best: boolean;
  /** Terms taken from the same supplier's earlier quote in the chat. */
  carried?: string[];
  quote?: string;
  chat_id?: string;
}

export interface QuoteGroup {
  product: string;
  quotes: QuoteRow[];
  store: { name: string; store: string; price: number; cost_now: number | null; sold_30d: number; match: number } | null;
}

export interface Draft {
  chat_id: string;
  text: string;
  made: string;
  problems: string[];
  note: string;
}

export interface Person {
  name: string;
  chats: number;
  last: string;
}

const enc = encodeURIComponent;

export const waApi = {
  status: () => call<WaStatus>('/whatsapp/status'),
  settings: (patch: { my_names?: string[]; date_order?: string }) => call<WaStatus>('/whatsapp/settings', 'PUT', patch),
  import: (filename: string, data_base64: string, kind = '', title = '') =>
    call<{ chat: Chat; new: number; skipped: number; needs_me: boolean }>('/whatsapp/import', 'POST', { filename, data_base64, kind, title }),
  chats: () => call<{ chats: Chat[] }>('/whatsapp/chats'),
  update: (id: string, patch: Partial<Pick<Chat, 'title' | 'kind' | 'product' | 'me'>>) => call<Chat>(`/whatsapp/chats/${enc(id)}`, 'PATCH', patch),
  remove: (id: string) => call<{ deleted: boolean }>(`/whatsapp/chats/${enc(id)}`, 'DELETE'),
  messages: (id: string, q = '', around = 0) =>
    call<{ chat: Chat; messages: Message[]; total: number }>(`/whatsapp/chats/${enc(id)}/messages?q=${enc(q)}&around=${around}&limit=200`),
  items: (id: string) => call<Items>(`/whatsapp/chats/${enc(id)}/items`),
  read: (id: string) => call<Items>(`/whatsapp/chats/${enc(id)}/read`, 'POST'),
  draft: (id: string, note: string) => call<Draft>(`/whatsapp/chats/${enc(id)}/draft`, 'POST', { note }),
  open: () => call<{ items: Item[] }>('/whatsapp/open'),
  people: () => call<{ people: Person[] }>('/whatsapp/people'),
  timeline: (person: string) => call<{ person: string; items: Item[] }>(`/whatsapp/timeline?person=${enc(person)}`),
  quotes: () => call<{ groups: QuoteGroup[]; store_connected: boolean }>('/whatsapp/quotes'),
  erase: () => call<WaStatus>('/whatsapp/erase', 'POST', { confirm: 'ERASE' }),
};

/** A file's bytes as base64, for the JSON upload. */
export async function fileBase64(file: Blob): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let bin = '';
  const step = 0x8000;
  for (let i = 0; i < bytes.length; i += step) bin += String.fromCharCode(...bytes.subarray(i, i + step));
  return btoa(bin);
}

export function moneyText(m: Money | null | undefined): string {
  if (!m) return '—';
  const sym = m.currency === 'USD' ? '$' : m.currency === 'EUR' ? '€' : m.currency === 'GBP' ? '£' : '';
  const n = m.amount.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return (sym ? `${sym}${n}` : `${n} ${m.currency}`) + (m.per_unit ? ' /unit' : '');
}

export function amountText(n: number | null | undefined, currency?: string | null): string {
  if (n === null || n === undefined) return '—';
  return moneyText({ amount: n, currency: currency || 'USD' });
}

/** "14 Dec 09:05" from "2026-12-14T09:05". */
export function stamp(ts: string | null | undefined): string {
  if (!ts) return '';
  const d = new Date(ts.length <= 10 ? `${ts}T00:00` : ts);
  if (Number.isNaN(d.getTime())) return ts;
  const day = d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
  return ts.length <= 10 ? day : `${day} ${ts.slice(11, 16)}`;
}

/** How a date relates to today: "today", "in 2 days", "3 days ago". */
export function dueWhen(due: string, today: string): string {
  const a = Date.parse(`${due}T00:00Z`);
  const b = Date.parse(`${today}T00:00Z`);
  const d = Math.round((a - b) / 86_400_000);
  if (d === 0) return 'today';
  if (d === 1) return 'tomorrow';
  if (d === -1) return 'yesterday';
  return d > 0 ? `in ${d} days` : `${-d} days ago`;
}

export const KIND_COLOR: Record<ItemKind, string> = {
  decision: 'var(--color-success)',
  commitment: 'var(--color-accent)',
  disagreement: 'var(--color-warning)',
  question: 'var(--color-text-secondary)',
  deadline: 'var(--color-accent)',
  quote: 'var(--color-text-secondary)',
};
