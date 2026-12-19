import { describe, expect, it } from 'vitest';
import { amountText, dueWhen, fileBase64, moneyText, stamp } from './api';

describe('whatsapp helpers', () => {
  it('writes money with its currency', () => {
    expect(moneyText({ amount: 7.25, currency: 'USD' })).toBe('$7.25');
    expect(moneyText({ amount: 0.9, currency: 'USD', per_unit: true })).toBe('$0.90 /unit');
    expect(moneyText({ amount: 52, currency: 'CNY' })).toBe('52.00 CNY');
    expect(moneyText(null)).toBe('—');
    expect(amountText(null)).toBe('—');
    expect(amountText(1630, 'USD')).toBe('$1,630.00');
  });

  it('says when a date is, from today', () => {
    expect(dueWhen('2026-12-17', '2026-12-17')).toBe('today');
    expect(dueWhen('2026-12-18', '2026-12-17')).toBe('tomorrow');
    expect(dueWhen('2026-12-21', '2026-12-17')).toBe('in 4 days');
    expect(dueWhen('2026-12-15', '2026-12-17')).toBe('2 days ago');
  });

  it('keeps the time of a message and the day of a date', () => {
    expect(stamp('2026-12-14T09:05')).toMatch(/09:05$/);
    expect(stamp('2026-12-14')).not.toMatch(/:/);
    expect(stamp('')).toBe('');
  });

  it('encodes a file for upload', async () => {
    const b64 = await fileBase64(new Blob(['héllo']));
    expect(new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)))).toBe('héllo');
  });
});
