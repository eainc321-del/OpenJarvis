import { describe, expect, it } from 'vitest';
import { dueText, markProblems } from './api';
import { cents, hoursText } from '../ops/api';

describe('markProblems', () => {
  it('highlights each flagged piece in place', () => {
    const parts = markProblems('It arrives on December 30 for $5.', [
      { text: 'December 30', why: 'date' },
      { text: '5', why: 'money' },
    ]);
    expect(parts.filter((p) => p.why).map((p) => p.text)).toEqual(['December 30', '5']);
    expect(parts.map((p) => p.text).join('')).toBe('It arrives on December 30 for $5.');
  });

  it('matches a bare number only as a whole number', () => {
    const parts = markProblems('Order 1050 costs 50 dollars', [{ text: '50', why: 'n' }]);
    expect(parts.filter((p) => p.why)).toHaveLength(1);
    expect(parts.find((p) => p.why)?.text).toBe('50');
    expect(parts.map((p) => p.text).join('')).toBe('Order 1050 costs 50 dollars');
  });
});

describe('dueText', () => {
  const now = 1_000_000;
  it('says how long is left or how late', () => {
    expect(dueText({ status: 'waiting', overdue: false, due_at: now + 5 * 3600 }, now)).toBe('Reply within 5 h');
    expect(dueText({ status: 'waiting', overdue: true, due_at: now - 3 * 3600 }, now)).toBe('Overdue by 3 h');
    expect(dueText({ status: 'waiting', overdue: true, due_at: now - 72 * 3600 }, now)).toBe('Overdue by 3 days');
    expect(dueText({ status: 'answered', overdue: false, due_at: now }, now)).toBe('');
  });
});

describe('operations helpers', () => {
  it('formats cents like the backend', () => {
    expect(cents(525000, 'CAD')).toBe('$5,250 CAD');
    expect(cents(1250, '')).toBe('$12.50');
    expect(cents(null)).toBe('—');
    expect(hoursText(5)).toBe('5 h');
    expect(hoursText(0.5)).toBe('30 min');
    expect(hoursText(72)).toBe('3 days');
  });
});
