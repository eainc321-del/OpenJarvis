import { describe, expect, it } from 'vitest';
import { takeSentences, toSpeakable } from './text';

describe('toSpeakable', () => {
  it('drops markdown, links, code and emoji', () => {
    const md = '## Plan\n- **Ship** the [order](https://x.io) today 🚀\n```js\nx()\n```\nUse `npm`.';
    expect(toSpeakable(md)).toBe('Plan\nShip the order today\nUse npm.');
  });
});

describe('takeSentences', () => {
  it('hands out the first sentence at once, then joins short ones', () => {
    const r = takeSentences('Certainly. Your orders are in. Three shipped today and one is late. More', false, true);
    expect(r.done).toEqual(['Certainly.', 'Your orders are in. Three shipped today and one is late.']);
    expect('Certainly. Your orders are in. Three shipped today and one is late. More'.slice(r.used)).toBe('More');
  });

  it('waits for more text when a full stop ends the buffer', () => {
    const r = takeSentences('It costs 3.', false);
    expect(r).toEqual({ done: [], used: 0 });
  });

  it('keeps short sentences until there is enough to say', () => {
    const r = takeSentences('Yes. Done. ', false);
    expect(r.done).toEqual([]);
    expect(r.used).toBe(0);
  });

  it('returns everything when final', () => {
    expect(takeSentences('Yes. Done', true)).toEqual({ done: ['Yes. Done'], used: 9 });
  });

  it('cuts very long run-on text', () => {
    const long = 'word '.repeat(120);
    const r = takeSentences(long, false);
    expect(r.done.length).toBe(1);
    expect(r.used).toBeGreaterThan(200);
  });

  it('ignores chunks with nothing to say', () => {
    expect(takeSentences('... ', true).done).toEqual([]);
  });
});
