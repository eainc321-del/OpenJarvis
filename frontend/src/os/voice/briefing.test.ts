import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// Node has no browser storage or window: small stand-ins.
const store = new Map<string, string>();
vi.stubGlobal('localStorage', {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  clear: () => store.clear(),
});
vi.stubGlobal('window', globalThis);

const personalCall = vi.fn();
vi.mock('../personal/api', () => ({ personalCall: (...a: unknown[]) => personalCall(...a) }));

const { todaysBriefing } = await import('./conversation');

describe('todaysBriefing', () => {
  beforeEach(() => {
    localStorage.clear();
    personalCall.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it('is given once a day', async () => {
    personalCall.mockResolvedValue({ text: ' Yesterday you made $44.98. ' });
    const monday = new Date(2026, 11, 14, 8);
    expect(await todaysBriefing(monday)).toBe('Yesterday you made $44.98.');
    expect(await todaysBriefing(new Date(2026, 11, 14, 19))).toBe('');
    expect(await todaysBriefing(new Date(2026, 11, 15, 8))).toBe('Yesterday you made $44.98.');
    expect(personalCall).toHaveBeenCalledTimes(2);
  });

  it('says nothing when nothing is on, and tries again later', async () => {
    personalCall.mockResolvedValue({ text: '' });
    const day = new Date(2026, 11, 14, 8);
    expect(await todaysBriefing(day)).toBe('');
    personalCall.mockResolvedValue({ text: 'Everything has shipped.' });
    expect(await todaysBriefing(day)).toBe('Everything has shipped.');
  });

  it('gives up quietly when the server is slow or down', async () => {
    personalCall.mockReturnValue(new Promise(() => {}));
    expect(await todaysBriefing(new Date(), 20)).toBe('');
    personalCall.mockRejectedValue(new Error('offline'));
    expect(await todaysBriefing(new Date())).toBe('');
  });
});
