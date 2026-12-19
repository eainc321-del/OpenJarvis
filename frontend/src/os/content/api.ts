// jarvis-os: Content (ADR 0019) at /v1/personal/content. Research numbers keep
// where and when they were read; ALFRED never posts anything.
import { personalCall as call } from '../personal/api';

export type Division = 'fitness' | 'peptides' | 'dropshipping' | 'other';
export const DIVISIONS: { id: Division; label: string; hint: string }[] = [
  { id: 'fitness', label: 'Fitness', hint: 'Personal training brand' },
  { id: 'peptides', label: 'Research peptides', hint: 'Regulated: rules check and a named reviewer' },
  { id: 'dropshipping', label: 'Online store', hint: 'Product videos' },
  { id: 'other', label: 'Other', hint: 'Start empty' },
];
export const PLATFORMS = ['YouTube', 'TikTok', 'Instagram', 'Facebook', 'Other'] as const;
export type Platform = (typeof PLATFORMS)[number];
export type Status = 'idea' | 'draft' | 'in_review' | 'approved' | 'scheduled' | 'posted';
export const STATUSES: { id: Status; label: string }[] = [
  { id: 'idea', label: 'Ideas' },
  { id: 'draft', label: 'Drafts' },
  { id: 'in_review', label: 'In review' },
  { id: 'approved', label: 'Approved' },
  { id: 'scheduled', label: 'Scheduled' },
  { id: 'posted', label: 'Posted' },
];

export interface ContentStatus {
  enabled: boolean;
  region: string;
  has_youtube_key: boolean;
  quota_used: number;
  quota_limit: number;
  brands: number;
  videos: number;
  items: number;
  writer: boolean;
}

export interface Brand {
  id: string;
  division: Division;
  name: string;
  audience: string;
  voice: string;
  topics: string[];
  platforms: string[];
  avoid: string;
  regulated: boolean;
}

export interface ScorePart {
  id: string;
  label: string;
  weight: number;
  value: number | null;
  shown: string;
}

export interface Score {
  score: number | null;
  parts: ScorePart[];
  missing: string[];
  how: string;
}

export interface Analysis {
  hook: string;
  structure: string;
  audience: string;
  editing: string;
  length: string;
  cta: string;
  why_it_works: string;
  to_try: string;
  basis: string;
  at: string;
}

export interface Video {
  id: string;
  brand_id: string;
  platform: Platform;
  url: string;
  title: string;
  description?: string;
  creator: string;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  followers: number | null;
  posted: string | null;
  length_s: number | null;
  read_at: string | null;
  read_from: string;
  notes: string;
  analysis: Analysis | null;
  score: Score;
}

export interface Finding {
  rule: string;
  severity: 'block' | 'warn';
  why: string;
  found: string[];
}

export interface Check {
  ok: boolean;
  blocked: boolean;
  findings: Finding[];
  regulated: boolean;
  note: string;
  ai?: { issues: { quote: string; why: string }[]; note: string };
}

export interface Script {
  hooks: string[];
  beats: string[];
  filming: string[];
  caption: string;
  hashtags: string[];
  cta: string;
}

export interface ContentItem {
  id: string;
  brand_id: string;
  title: string;
  platform: string;
  status: Status;
  notes: string;
  script: Script | null;
  inspiration_id: string | null;
  copy_check: { ok: boolean; copied: string[]; how: string } | null;
  compliance: Check | null;
  review: { by: string; at: string } | null;
  scheduled: string | null;
  posted_url: string;
  updated: string;
}

export interface OwnSummary {
  platform: string;
  posts: number;
  last_30: number;
  avg_views: number | null;
  median_views: number | null;
  best_day: string | null;
  best_day_posts: number;
  top: { title: string; date: string | null; views: number; engagement: number | null; url: string }[];
  read_from: string;
}

const enc = encodeURIComponent;

export const contentApi = {
  status: () => call<ContentStatus>('/content/status'),
  setKey: (key: string) => call<ContentStatus>('/content/youtube-key', 'PUT', { key }),
  setRegion: (region: string) => call<ContentStatus>('/content/region', 'PUT', { region }),
  brands: () => call<{ brands: Brand[] }>('/content/brands'),
  addBrand: (division: Division, name?: string) => call<Brand>('/content/brands', 'POST', { division, ...(name ? { name } : {}) }),
  updateBrand: (id: string, patch: Partial<Omit<Brand, 'id' | 'division'>>) => call<Brand>(`/content/brands/${enc(id)}`, 'PATCH', patch),
  removeBrand: (id: string) => call<{ deleted: boolean }>(`/content/brands/${enc(id)}`, 'DELETE'),
  videos: (brandId: string) => call<{ videos: Video[] }>(`/content/videos?brand_id=${enc(brandId)}`),
  addVideo: (v: Record<string, string>) => call<Video>('/content/videos', 'POST', v),
  updateVideo: (id: string, v: Record<string, string>) => call<Video>(`/content/videos/${enc(id)}`, 'PATCH', v),
  removeVideo: (id: string) => call<{ deleted: boolean }>(`/content/videos/${enc(id)}`, 'DELETE'),
  analyse: (id: string) => call<Video>(`/content/videos/${enc(id)}/analyse`, 'POST'),
  trends: (brand_id: string, query: string, days: number) =>
    call<{ query: string; videos: Video[]; quota: ContentStatus }>('/content/trends', 'POST', { brand_id, query, days }),
  importOwn: (platform: string, csv: string) => call<{ posts: number; skipped: number; summary: OwnSummary[] }>('/content/own', 'POST', { platform, csv }),
  own: () => call<{ platforms: OwnSummary[] }>('/content/own'),
  addIdea: (brand_id: string, title: string, notes = '') => call<ContentItem>('/content/ideas', 'POST', { brand_id, title, notes }),
  writeScript: (body: { brand_id: string; idea?: string; video_id?: string; platform?: string; item_id?: string }) =>
    call<ContentItem>('/content/scripts', 'POST', body),
  items: (brandId = '') => call<{ items: ContentItem[] }>(`/content/items?brand_id=${enc(brandId)}`),
  updateItem: (id: string, patch: Record<string, unknown>) => call<ContentItem>(`/content/items/${enc(id)}`, 'PATCH', patch),
  submit: (id: string) => call<ContentItem>(`/content/items/${enc(id)}/submit`, 'POST'),
  removeItem: (id: string) => call<{ deleted: boolean }>(`/content/items/${enc(id)}`, 'DELETE'),
  check: (text: string, brand_id: string, ai = false) => call<Check>('/content/check', 'POST', { text, brand_id, ai }),
  calendar: (month: string) => call<{ month: string; items: Pick<ContentItem, 'id' | 'brand_id' | 'title' | 'platform' | 'status' | 'scheduled' | 'posted_url'>[] }>(`/content/calendar?month=${enc(month)}`),
  erase: () => call<ContentStatus>('/content/erase', 'POST', { confirm: 'ERASE' }),
};

/** 1.2M, 45K, 980. */
export function compact(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n >= 10_000_000 ? 0 : 1).replace(/\.0$/, '')}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(n >= 10_000 ? 0 : 1).replace(/\.0$/, '')}K`;
  return String(n);
}

export function duration(s: number | null | undefined): string {
  if (!s && s !== 0) return '';
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/** The weeks of a month, Monday first, as ISO dates ('' for padding). */
export function monthGrid(month: string): string[][] {
  const [y, m] = month.split('-').map(Number);
  const first = new Date(Date.UTC(y, m - 1, 1));
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const lead = (first.getUTCDay() + 6) % 7;
  const cells: string[] = Array(lead).fill('');
  for (let d = 1; d <= days; d++) cells.push(`${month}-${String(d).padStart(2, '0')}`);
  while (cells.length % 7) cells.push('');
  const weeks: string[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split('-').map(Number);
  const d = new Date(Date.UTC(y, m - 1 + by, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`;
}

/** The whole script as one text, for copying. */
export function scriptText(title: string, s: Script): string {
  return [
    title,
    '',
    'Hooks:',
    ...s.hooks.map((h, i) => `${i + 1}. ${h}`),
    '',
    'Beats:',
    ...s.beats.map((b, i) => `${i + 1}. ${b}`),
    '',
    'Filming:',
    ...s.filming.map((f) => `- ${f}`),
    '',
    `Caption: ${s.caption}`,
    `Hashtags: ${s.hashtags.map((h) => `#${h}`).join(' ')}`,
    `Call to action: ${s.cta}`,
  ].join('\n');
}
