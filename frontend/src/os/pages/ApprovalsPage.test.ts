import { describe, expect, it } from 'vitest';
import { postponeChoices } from './ApprovalsPage';

describe('postponeChoices', () => {
  it('offers an hour, tomorrow 9am and next week', () => {
    const now = new Date(2026, 11, 17, 20, 15, 0);
    const [hour, tomorrow, week] = postponeChoices(now);
    expect(hour.until).toBe(Math.round(now.getTime() / 1000) + 3600);
    const t = new Date(tomorrow.until * 1000);
    expect([t.getDate(), t.getHours(), t.getMinutes()]).toEqual([18, 9, 0]);
    const w = new Date(week.until * 1000);
    expect([w.getDate(), w.getHours()]).toEqual([24, 9]);
  });
});
