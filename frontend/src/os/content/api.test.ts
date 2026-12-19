import { describe, expect, it } from 'vitest';
import { compact, duration, monthGrid, scriptText, shiftMonth } from './api';

describe('content helpers', () => {
  it('shortens big numbers', () => {
    expect(compact(1_200_000)).toBe('1.2M');
    expect(compact(45_300)).toBe('45K');
    expect(compact(1_500)).toBe('1.5K');
    expect(compact(980)).toBe('980');
    expect(compact(null)).toBe('—');
  });

  it('writes video lengths', () => {
    expect(duration(45)).toBe('45s');
    expect(duration(723)).toBe('12:03');
    expect(duration(null)).toBe('');
  });

  it('lays a month out Monday first', () => {
    const weeks = monthGrid('2026-12'); // 1 Dec 2026 is a Tuesday
    expect(weeks[0]).toEqual(['', '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05', '2026-12-06']);
    expect(weeks.flat().filter(Boolean)).toHaveLength(31);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
    expect(shiftMonth('2026-12', 1)).toBe('2027-01');
    expect(shiftMonth('2026-01', -1)).toBe('2025-12');
  });

  it('copies a script as plain text', () => {
    const t = scriptText('Plank', { hooks: ['A'], beats: ['B'], filming: ['C'], caption: 'D', hashtags: ['core'], cta: 'E' });
    expect(t).toContain('1. A');
    expect(t).toContain('Hashtags: #core');
  });
});
