// jarvis-os: Health (ADR 0015): glucose, patterns, the log (/v1/personal/health).
// Read-only, not a medical device, never doses.
import { personalCall as call } from '../personal/api';

export type Trend = '' | 'falling_fast' | 'falling' | 'falling_slow' | 'steady' | 'rising_slow' | 'rising' | 'rising_fast';
export type ReadingState = 'not_connected' | 'no_data' | 'history_only' | 'live' | 'stale' | 'disconnected';

export interface HealthSettings {
  source: '' | 'librelinkup' | 'nightscout';
  region: string;
  patient: string;
  ns_url: string;
  range_low: number;
  range_high: number;
  alert_low: number;
  alert_high: number;
  alert_fall: boolean;
  alert_stale: number;
  ai: 'local' | 'cloud';
  local_model: string;
  tir_goal: number;
  sessions_goal: number;
  weight_goal: number | null;
}

export interface HealthStatus {
  enabled: boolean;
  source: HealthSettings['source'];
  source_name: string;
  connected: boolean;
  account: string;
  error: string;
  readings: number;
  span: [number, number] | null;
  settings: HealthSettings;
  disclaimer: string;
  alert_note: string;
  health_model: string;
  local_models: string[];
}

export interface Now {
  state: ReadingState;
  connected: boolean;
  source: string;
  error: string;
  disclaimer: string;
  value?: number;
  ts?: number;
  age_minutes?: number;
  age_text?: string;
  trend?: Trend;
  arrow?: string;
  trend_text?: string;
  band?: 'low' | 'in' | 'high';
  source_name?: string;
}

export interface Stats {
  readings: number;
  hours: number;
  mean: number;
  sd: number;
  cv: number;
  gmi: number;
  very_low: number;
  low: number;
  in_range: number;
  high: number;
  very_high: number;
  below: number;
  above: number;
  min: number;
  max: number;
  range: [number, number];
  coverage?: number;
}

export interface Summary {
  period: string;
  label: string;
  stats: Stats | null;
  previous: Stats | null;
  goal: number;
}

export interface LogEntry {
  id: string;
  ts: number;
  day: string;
  time: string;
  kind: 'meal' | 'insulin' | 'exercise' | 'sleep' | 'weight' | 'note';
  source: string;
  text?: string;
  carbs?: number | null;
  units?: number;
  insulin?: string;
  activity?: string;
  minutes?: number;
  intensity?: string;
  hours?: number;
  quality?: number;
  kg?: number;
}

export interface Point { t: number; v: number }

export interface DayGraph {
  view: 'day' | 'week';
  day: string;
  start: number;
  end: number;
  points: Point[];
  scans: Point[];
  logs: LogEntry[];
  range: [number, number];
  summary: Stats | null;
}

export interface OverlayGraph {
  view: 'overlay';
  day: string;
  days: { day: string; points: { m: number; v: number }[] }[];
  range: [number, number];
}

export interface Patterns {
  days: number;
  findings: string[];
  by_time: { part: string; hours: string; in_range: number | null; below: number | null; above: number | null; mean: number | null }[];
  by_activity: { activity: string; sessions: number; average_change: number | null; lowest_after: number | null; lows: number }[];
  nights: { day: string; lowest: number; highest: number; lows: number; highs: number; low_at: string[] }[];
}

export interface Training {
  days: number;
  text: string;
  sessions: { day: string; time: string; activity: string; minutes: number; start: number | null; end: number | null; change: number | null; lowest_after: number | null }[];
}

export interface Report {
  kind: 'daily' | 'weekly' | 'monthly';
  label: string;
  text: string;
  stats: Stats | null;
  logged: Record<string, number>;
}

export type NewLog = Partial<Omit<LogEntry, 'id' | 'ts' | 'day' | 'time' | 'source'>> & { kind: LogEntry['kind']; when?: string };

export const healthApi = {
  status: () => call<HealthStatus>('/health/status'),
  enable: (enabled: boolean) => call<unknown>('/modules/health', 'PUT', { enabled }),
  connectLibre: (email: string, password: string, region = '') =>
    call<HealthStatus>('/health/connect/librelinkup', 'POST', { email, password, region }),
  connectNightscout: (url: string, token: string) =>
    call<HealthStatus>('/health/connect/nightscout', 'POST', { url, token }),
  disconnect: () => call<HealthStatus>('/health/disconnect', 'POST'),
  erase: () => call<HealthStatus>('/health/erase', 'POST', { confirm: 'ERASE' }),
  importCsv: (text: string, order = '') =>
    call<{ readings: number; added: number; logs: number; span: [number, number] | null; order: string; unit: string }>(
      '/health/import', 'POST', { text, order }),
  saveSettings: (s: Partial<HealthSettings>) => call<HealthStatus>('/health/settings', 'PUT', s),
  now: () => call<Now>('/health/now'),
  sync: () => call<{ synced: boolean; added: number; error?: string; now: Now }>('/health/sync', 'POST'),
  summary: (period: string) => call<Summary>(`/health/summary?period=${encodeURIComponent(period)}`),
  graph: (view: string, day = '') =>
    call<DayGraph | OverlayGraph>(`/health/graph?view=${view}${day ? `&day=${day}` : ''}`),
  patterns: (days = 14) => call<Patterns>(`/health/patterns?days=${days}`),
  training: (days = 7) => call<Training>(`/health/training?days=${days}`),
  report: (kind: string) => call<Report>(`/health/report/${kind}`),
  logs: (days = 7) => call<{ logs: LogEntry[] }>(`/health/logs?days=${days}`),
  addLog: (entry: NewLog) => call<LogEntry>('/health/logs', 'POST', entry),
  deleteLog: (id: string) => call<{ deleted: boolean }>(`/health/logs/${encodeURIComponent(id)}`, 'DELETE'),
};

/** One line about a log entry, for lists and graph markers. */
export function describeLog(e: LogEntry): string {
  switch (e.kind) {
    case 'meal':
      return [e.text, e.carbs != null ? `${e.carbs} g carbs` : ''].filter(Boolean).join(', ') || 'Meal';
    case 'insulin':
      return `${e.units} units ${e.insulin ?? ''} insulin (record)`.replace('  ', ' ');
    case 'exercise':
      return `${(e.activity ?? 'exercise').replace(/^./, (c) => c.toUpperCase())}, ${e.minutes} min${e.intensity ? `, ${e.intensity}` : ''}`;
    case 'sleep':
      return `${e.hours} h sleep${e.quality ? `, quality ${e.quality}/5` : ''}`;
    case 'weight':
      return `${e.kg} kg`;
    default:
      return e.text ?? 'Note';
  }
}

/** Colour for a glucose value against the owner's range. */
export function bandColor(v: number, range: [number, number]): string {
  if (v < 3.0) return 'var(--color-error)';
  if (v < range[0]) return '#E0A458';
  if (v > 13.9) return '#C08BE0';
  if (v > range[1]) return 'var(--color-warning)';
  return 'var(--color-success)';
}

export const STATE_LABEL: Record<ReadingState, string> = {
  not_connected: 'Not connected',
  no_data: 'Waiting for readings',
  history_only: 'History only',
  live: 'Live',
  stale: 'Not current',
  disconnected: 'Disconnected',
};
