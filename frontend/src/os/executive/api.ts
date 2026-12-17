// jarvis-os: the executive layer (ADR 0014): plan, goals, briefings,
// recommendations, memory, calendar and AI costs (/v1/personal/...).
import { personalCall as call } from '../personal/api';

export type Horizon = 'immediate' | 'today' | 'tomorrow' | 'week' | 'month' | 'quarter' | 'year' | 'long_term';

export const HORIZONS: { id: Horizon; label: string }[] = [
  { id: 'immediate', label: 'Right now' },
  { id: 'today', label: 'Today' },
  { id: 'tomorrow', label: 'Tomorrow' },
  { id: 'week', label: 'This week' },
  { id: 'month', label: 'This month' },
  { id: 'quarter', label: 'This quarter' },
  { id: 'year', label: 'This year' },
  { id: 'long_term', label: 'Long term' },
];

export interface Goal {
  id: string;
  title: string;
  horizon: Horizon;
  label: string;
  workspace: string;
  workspace_name?: string;
  notes: string;
  due: string;
  status: 'open' | 'done' | 'dropped';
  overdue: boolean;
  due_today: boolean;
  created_at: number;
  done_at: number | null;
}

export interface PlanItem {
  key: string;
  rank: number;
  title: string;
  why: string;
  source: string;
  basis: 'fact' | 'assumption';
  kind: string;
  link: string;
  workspace: string;
  when: string;
}

export interface PlanChange {
  at: string;
  added: { title: string; why: string }[];
  removed: { title: string; why: string }[];
}

export interface Plan {
  day: string;
  made_at: string;
  updated_at: string;
  items: PlanItem[];
  gaps: string[];
  changes: PlanChange[];
  workspace: string;
  spoken: string;
}

export interface BriefingSection {
  title: string;
  text: string;
  source: string;
}

export type BriefingKind = 'morning' | 'evening' | 'weekly';

export interface Briefing {
  kind: BriefingKind;
  title: string;
  day: string;
  created_at: string;
  sections: BriefingSection[];
  spoken: string;
}

export interface BriefingSettings {
  morning: string;
  evening: string;
  weekly_day: string;
}

export type Level = 'low' | 'medium' | 'high';

export interface Recommendation {
  id: string;
  action: string;
  reasoning: string;
  evidence: string[];
  assumptions: string[];
  benefit: string;
  risks: string;
  cost: string;
  time: string;
  urgency: Level;
  confidence: Level;
  alternatives: string[];
  approvals: string;
  next_steps: string[];
  status: 'open' | 'taken' | 'dismissed';
  workspace: string;
  created_at: number;
}

export type MemoryKind = 'fact' | 'preference' | 'decision' | 'person' | 'note';

export const MEMORY_KINDS: { id: MemoryKind; label: string }[] = [
  { id: 'fact', label: 'Fact' },
  { id: 'preference', label: 'Preference' },
  { id: 'decision', label: 'Decision' },
  { id: 'person', label: 'Person' },
  { id: 'note', label: 'Note' },
];

export interface MemoryItem {
  id: string;
  text: string;
  kind: MemoryKind;
  source: string;
  detail: string;
  pinned: boolean;
  created_at: number;
  updated_at: number;
}

export interface Decision {
  at: number;
  kind: string;
  title: string;
  detail: string;
  source: string;
}

export interface CalendarEvent {
  title: string;
  start: string;
  end: string;
  all_day: boolean;
  location: string;
}

export interface CalendarStatus {
  connected: boolean;
  has_client: boolean;
  scope: string;
  redirect_uri: string;
  events: CalendarEvent[];
  error: string;
}

export interface CostSettings {
  enabled: boolean;
  quick: string;
  chat: string;
  deep: string;
  fallback: string;
  daily_usd: number;
  monthly_usd: number;
  warn_pct: number;
}

export interface Spend {
  spent: number;
  limit: number;
  pct: number;
}

export interface Ledger {
  ts: number;
  day: string;
  model: string;
  requested: string;
  task: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost: number;
  estimated: boolean;
  workspace: string;
}

export interface CostReport {
  settings: CostSettings;
  status: { today: Spend; month: Spend; over: '' | 'daily' | 'monthly'; allowed_today: boolean };
  by_model: Record<string, { calls: number; cost: number; tokens: number }>;
  by_task: Record<string, { calls: number; cost: number; tokens: number }>;
  by_day: { day: string; cost: number }[];
  estimated_share: number;
  recent: Ledger[];
  month: string;
  prices_from: string;
  local_models: string[];
}

export const execApi = {
  plan: () => call<Plan>('/executive/plan'),
  goals: (status: 'open' | 'done' | 'dropped' | 'all' = 'open') => call<{ goals: Goal[] }>(`/executive/goals?status=${status}`),
  addGoal: (g: { title: string; horizon: Horizon; due?: string; notes?: string }) => call<Goal>('/executive/goals', 'POST', g),
  changeGoal: (id: string, c: Partial<Pick<Goal, 'title' | 'horizon' | 'due' | 'notes' | 'status'>>) =>
    call<Goal>(`/executive/goals/${id}`, 'PATCH', c),
  deleteGoal: (id: string) => call<{ deleted: string }>(`/executive/goals/${id}`, 'DELETE'),
  briefings: () => call<{ briefings: Briefing[] }>('/executive/briefings'),
  makeBriefing: (kind: BriefingKind) => call<Briefing>(`/executive/briefings/${kind}`, 'POST'),
  settings: () => call<BriefingSettings>('/executive/settings'),
  saveSettings: (s: Partial<BriefingSettings>) => call<BriefingSettings>('/executive/settings', 'PUT', s),
  recommendations: (status: 'open' | 'taken' | 'dismissed' | 'all' = 'open') =>
    call<{ recommendations: Recommendation[] }>(`/executive/recommendations?status=${status}`),
  decide: (id: string, status: Recommendation['status']) => call<Recommendation>(`/executive/recommendations/${id}`, 'PUT', { status }),
  deleteRecommendation: (id: string) => call<{ deleted: string }>(`/executive/recommendations/${id}`, 'DELETE'),
  memory: (q = '', kind = '') => call<{ items: MemoryItem[]; workspace: string }>(`/memory?q=${encodeURIComponent(q)}&kind=${kind}`),
  remember: (text: string, kind: MemoryKind, pinned = false) => call<MemoryItem>('/memory', 'POST', { text, kind, pinned }),
  changeMemory: (id: string, c: Partial<Pick<MemoryItem, 'text' | 'kind' | 'pinned'>>) => call<MemoryItem>(`/memory/${id}`, 'PATCH', c),
  forget: (id: string) => call<{ deleted: string }>(`/memory/${id}`, 'DELETE'),
  forgetAll: () => call<{ deleted: number }>('/memory', 'DELETE'),
  decisions: () => call<{ decisions: Decision[] }>('/executive/decisions'),
  calendar: () => call<CalendarStatus>('/executive/calendar'),
  connectCalendar: (client_id: string, client_secret: string) => call<{ url: string }>('/executive/calendar/connect', 'POST', { client_id, client_secret }),
  disconnectCalendar: () => call<{ connected: boolean }>('/executive/calendar/disconnect', 'POST'),
  costs: () => call<CostReport>('/costs'),
  saveCosts: (s: Partial<CostSettings>) => call<CostReport>('/costs/settings', 'PUT', s),
  allowToday: () => call<CostReport['status']>('/costs/allow-today', 'POST'),
};

export function money(n: number): string {
  return n < 0.01 && n > 0 ? '<$0.01' : `$${n.toFixed(2)}`;
}

export function dayTime(ts: number): string {
  const d = new Date(ts * 1000);
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? `Today ${time}` : `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })} ${time}`;
}
