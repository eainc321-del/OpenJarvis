import { describe, expect, it } from 'vitest';
import { big, niceTicks, pct, priceText, rangeFor } from './format';

describe('niceTicks', () => {
  it('picks round steps inside the range', () => {
    expect(niceTicks(101.3, 148.9, 5)).toEqual([110, 120, 130, 140]);
    expect(niceTicks(0.0123, 0.0189, 4)).toEqual([0.014, 0.016, 0.018]);
  });
  it('copes with a flat range', () => {
    expect(niceTicks(5, 5)).toEqual([5]);
  });
});

describe('formatting', () => {
  it('shows prices with decimals for their size', () => {
    expect(priceText(64321.5)).toBe('64,322');
    expect(priceText(182.456)).toBe('182.46');
    expect(priceText(0.08312)).toBe('0.0831');
  });
  it('shows large money and signed percentages', () => {
    expect(big(2.5e12)).toBe('$2.50T');
    expect(big(-3.2e9)).toBe('−$3.20B');
    expect(pct(4.26)).toBe('+4.3%');
    expect(pct(-1)).toBe('-1.0%');
    expect(pct(null)).toBe('—');
  });
});

describe('rangeFor', () => {
  it('asks for more history than it shows so the 200-day average is filled', () => {
    expect(rangeFor('1y', 'stock')).toEqual({ bars: 252, fetch: 400 });
    expect(rangeFor('5y', 'stock')).toEqual({ bars: 1260, fetch: 1300 });
  });
  it('keeps crypto to the year CoinGecko gives for free', () => {
    expect(rangeFor('3m', 'crypto')).toEqual({ bars: 90, fetch: 365 });
    expect(rangeFor('5y', 'crypto')).toEqual({ bars: 365, fetch: 365 });
  });
});
