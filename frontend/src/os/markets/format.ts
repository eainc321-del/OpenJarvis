// jarvis-os: number formatting for the Markets page.

/** Round axis ticks between lo and hi, about `count` of them. */
export function niceTicks(lo: number, hi: number, count = 5): number[] {
  if (!(hi > lo)) return [lo];
  const raw = (hi - lo) / Math.max(1, count);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= raw) ?? 10 * mag;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)));
  return out;
}

/** A price without a currency sign, with sensible decimals for its size. */
export function priceText(v: number): string {
  const a = Math.abs(v);
  const d = a >= 1000 ? 0 : a >= 1 ? 2 : a >= 0.01 ? 4 : 6;
  return v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
}

export function usd(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  if (Math.abs(v) >= 1) return `$${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return `$${v.toPrecision(4)}`;
}

/** Large money amounts: $1.23B. */
export function big(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  const a = Math.abs(v);
  const sign = v < 0 ? '−' : '';
  if (a >= 1e12) return `${sign}$${(a / 1e12).toFixed(2)}T`;
  if (a >= 1e9) return `${sign}$${(a / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(2)}M`;
  return `${sign}${usd(a)}`;
}

export function pct(v: number | null | undefined, signed = true): string {
  if (v === null || v === undefined) return '—';
  return `${signed && v > 0 ? '+' : ''}${v.toFixed(1)}%`;
}

/** Trading days shown for each range; crypto trades every day. */
export const RANGES = [
  { id: '3m', label: '3M', stock: 63, crypto: 90, fetch: 400 },
  { id: '6m', label: '6M', stock: 126, crypto: 180, fetch: 400 },
  { id: '1y', label: '1Y', stock: 252, crypto: 365, fetch: 400 },
  { id: '2y', label: '2Y', stock: 504, crypto: 0, fetch: 800 },
  { id: '5y', label: '5Y', stock: 1260, crypto: 0, fetch: 1300 },
] as const;

export type RangeId = (typeof RANGES)[number]['id'];

/** How many bars to show and how many days to ask for. */
export function rangeFor(id: RangeId, kind: string): { bars: number; fetch: number } {
  const r = RANGES.find((x) => x.id === id) ?? RANGES[2];
  if (kind === 'crypto') return { bars: r.crypto || 365, fetch: 365 };
  return { bars: r.stock, fetch: r.fetch };
}
