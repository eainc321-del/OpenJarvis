import { describe, expect, it } from 'vitest';
import { bandColor, describeLog, type LogEntry } from './api';

const base = { id: 'x', ts: 0, day: '2026-12-17', time: '18:00', source: 'you' };

describe('describeLog', () => {
  it('says what was logged in a line', () => {
    expect(describeLog({ ...base, kind: 'meal', text: 'Chicken wrap', carbs: 45 } as LogEntry)).toBe('Chicken wrap, 45 g carbs');
    expect(describeLog({ ...base, kind: 'exercise', activity: 'boxing', minutes: 60, intensity: 'high' } as LogEntry)).toBe('Boxing, 60 min, high');
    expect(describeLog({ ...base, kind: 'insulin', units: 4, insulin: 'rapid' } as LogEntry)).toBe('4 units rapid insulin (record)');
    expect(describeLog({ ...base, kind: 'weight', kg: 78.4 } as LogEntry)).toBe('78.4 kg');
  });
});

describe('bandColor', () => {
  it('follows the bands around the owner\'s range', () => {
    const r: [number, number] = [3.9, 10];
    expect(bandColor(2.8, r)).toBe('var(--color-error)');
    expect(bandColor(3.5, r)).toBe('#E0A458');
    expect(bandColor(6, r)).toBe('var(--color-success)');
    expect(bandColor(12, r)).toBe('var(--color-warning)');
    expect(bandColor(15, r)).toBe('#C08BE0');
  });
});
