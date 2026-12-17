# ADR 0012: Markets module (stocks and crypto research)

Status: Accepted (2026-12-17)

## Context

The owner asked for a stock and crypto researcher (PERSONAL_PLAN.md, M4). It must be useful by voice and on screen, cost nothing to run, and never trade or tell the owner what to buy.

## Decision

**A module like the Store** (ADR 0011): `src/openjarvis/modules/markets/`, off by default, settings in `modules.json` under `markets` (watchlist, price alerts, daily move threshold).

**Data sources.** Both are read-only.
- **Crypto: CoinGecko's public API, no key.** `/search` finds coins; `/coins/markets` gives price, 24-hour, 7-day and 30-day change and a 7-day sparkline in one call for the whole watchlist; `/coins/{id}` gives research facts.
  - The free API allows only a few calls a minute. Alfred therefore:
    - caches prices for 60 seconds and coin lookups for a day;
    - tries once more after 3 seconds when told "too many requests";
    - keeps showing the last good price if CoinGecko still refuses.
- **Stocks: Finnhub's free plan, with a free key** the owner pastes on the Markets page (guided; checked against a live quote before saving; kept in the private secrets file).
  - Calls used: quote, company profile, key metrics, analyst recommendation counts, earnings calendar, company news and symbol search.
  - Rejected alternatives: Yahoo Finance has no official API and rate-limits scripts; Alpha Vantage's free plan allows 25 calls a day.

**Finding symbols.** "SOL", "Solana" and "$BTC" are crypto when a coin in the top 200 by market cap matches the symbol or name exactly; otherwise the text is treated as a stock ticker, or searched on Finnhub when a key is set. A small coin that shares a stock's ticker (an "AAPL" token) doesn't win. The owner can force stock or crypto. If CoinGecko is down, a stock can still be added.

**Alfred's tools** (only while the module is on): `markets_watchlist`, `markets_research`, `markets_watchlist_add`, `markets_watchlist_remove`, `markets_set_alert`. They change only Alfred's own lists on this PC, so they need no approval. While the module is on, the prompt note tells Alfred:
- to use these tools, plus web search for wider news;
- to quote figures with their dates;
- never to say buy, sell or hold, and never to predict prices;
- to give facts for and against evenly, and that he cannot trade.

**Alerts and briefing.**
- Price alerts: one line per symbol and direction ("Bitcoin below $40,000").
- Daily-move alerts: on by default when anything on the watchlist moves 5% or more in a day; 0 turns them off.
- Each alert pops up once a day through the same alerts feed as the Store.
- The three biggest movers join the spoken briefing.
- The daily briefing pop-up now runs when either Store or Markets is on, and links to Markets when the Store is off.

**Screen:** Personal → Markets.
- A disclaimer banner and the Finnhub key guide.
- A watchlist with price, today, 7- and 30-day change and a week's sparkline for crypto, refreshed every minute.
- Click any row for research: facts, analyst ratings labelled "what Wall Street analysts say, not Alfred", next earnings date and the week's news.
- Price alerts, the move threshold and the briefing time.

**Not in this version:** holdings from an exchange or brokerage, unusual-volume alerts, WhatsApp alerts and filings summaries. Alfred can already summarise filings and news on request with web search.

## Consequences

- Crypto works with no setup; stocks need one free sign-up.
- CoinGecko's limits can leave a row empty for a minute after many quick changes. The page says so and fills in on the next refresh.
- Finnhub's free plan has no 7- or 30-day change on the quote, so those columns stay empty for stocks; research shows 5-day, 13-week, 52-week and year-to-date returns instead.
