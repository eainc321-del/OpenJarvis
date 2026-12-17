import { describe, expect, it } from 'vitest';
import { preferredClaude } from './preferred-claude';

describe('preferredClaude', () => {
  it('picks the newest Opus, then Sonnet, else nothing', () => {
    expect(preferredClaude(['qwen3.5:9b', 'claude-sonnet-5-5', 'claude-opus-5-5', 'claude-opus-4-6'])).toBe('claude-opus-5-5');
    expect(preferredClaude(['qwen3.5:9b', 'claude-haiku-5-5', 'claude-sonnet-5-5'])).toBe('claude-sonnet-5-5');
    expect(preferredClaude(['qwen3.5:9b', 'gpt-5'])).toBe('');
  });
});
