import { describe, expect, it } from 'vitest';
import { contextFor } from './context';

describe('contextFor', () => {
  it('follows the last tool Alfred used', () => {
    expect(contextFor([
      { role: 'user', content: 'how are things?' },
      { role: 'assistant', content: '…', toolCalls: [{ tool: 'executive_today_plan' }, { tool: 'store_orders_to_ship' }] },
    ])).toBe('store');
    expect(contextFor([{ role: 'assistant', content: '', toolCalls: [{ tool: 'markets_quotes' }] }])).toBe('markets');
    expect(contextFor([{ role: 'assistant', content: '', toolCalls: [{ tool: 'memory_remember' }] }])).toBe('memory');
  });

  it('falls back to the words of the last request', () => {
    expect(contextFor([{ role: 'user', content: 'How is bitcoin doing?' }])).toBe('markets');
    expect(contextFor([{ role: 'user', content: 'What should I do today?' }])).toBe('executive');
    expect(contextFor([{ role: 'user', content: 'Any orders waiting to ship?' }])).toBe('store');
    expect(contextFor([{ role: 'user', content: 'Tell me a joke' }])).toBeNull();
    expect(contextFor([])).toBeNull();
  });

  it('ignores tools from long ago', () => {
    const old = { role: 'assistant', content: '', toolCalls: [{ tool: 'store_sales' }] };
    const chat = Array.from({ length: 5 }, () => ({ role: 'user', content: 'hello' }));
    expect(contextFor([old, ...chat])).toBeNull();
  });
});
