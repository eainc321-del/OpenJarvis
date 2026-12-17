import { describe, expect, it } from 'vitest';
import { CORE_STATES, streamingState } from './core-state';

describe('streamingState', () => {
  it('thinks when no tool runs', () => {
    expect(streamingState([])).toBe('thinking');
    expect(streamingState([{ tool: 'store_propose_price', status: 'success' }])).toBe('thinking');
  });
  it('researches while only look-up tools run', () => {
    expect(streamingState([{ tool: 'markets_research', status: 'running' }])).toBe('researching');
    expect(streamingState([{ tool: 'store_sales', status: 'running' }])).toBe('researching');
  });
  it('executes when a tool prepares or changes something', () => {
    expect(streamingState([
      { tool: 'markets_research', status: 'running' },
      { tool: 'store_propose_price', status: 'running' },
    ])).toBe('executing');
  });
  it('lists every state with a hint', () => {
    const ids = CORE_STATES.map((s) => s.id);
    for (const id of ['researching', 'executing', 'done', 'offline', 'approval']) expect(ids).toContain(id);
    expect(CORE_STATES.every((s) => s.hint)).toBe(true);
  });
});
