# ADR 0018: Markets research: charts, filings, screening, reports, holdings

- Status: Accepted
- Date: 2026-12-19
- Phase: E (ALFRED master plan)

## Context

ADR 0012 gave ALFRED a watchlist, quotes, coin and company facts, alerts and
news. Phase E adds charts with indicators, more kinds of asset, company
accounts, labelled news, a Sharia screen, written research reports and a
read-only portfolio. Research only stays the rule: ALFRED never trades,
never says buy, sell or hold, and never predicts a price. The owner asked
that nothing paid is switched on without approval.

## Decisions

### 1. Free sources only
| Need | Source | Access |
|---|---|---|
| Daily history for stocks, funds and currencies; currency quotes | Twelve Data | Free key the owner adds (personal use, 8 calls a minute, 800 a day) |
| Daily history for coins (up to a year) | CoinGecko | No key |
| Company accounts and filings | SEC EDGAR | No key; the SEC asks for a contact email, which the owner enters |

Stooq was unreachable from our test machine and Yahoo is unofficial
(rejected in ADR 0012). A paid provider can replace Twelve Data later
behind the same `series()`/`quote()` calls, with the owner's approval.

### 2. Indices and commodities through funds
Free index and commodity data isn't available, so "S&P 500", "gold", "oil"
and the like resolve to a fund that tracks them (SPY, GLD, USO, ...). Every
screen and answer names the fund and what it tracks. A ticker typed in
capitals (for example `GLD`) is taken as written.

### 3. Indicators are computed here and checked against pandas
`markets/indicators.py` computes SMA, EMA, RSI (Wilder), MACD (12/26/9),
volatility (log returns, yearly), ATR, largest fall, and support and
resistance from clustered past turning points. Tests compare each with a
pandas reference on sample data. Every view and report says "analysis of
past prices, not a prediction"; levels are "prices where it turned before".

### 4. Company accounts from what was filed
`markets/fundamentals.py` reads EDGAR company facts: yearly (10-K, 20-F,
40-F) revenue, income, earnings per share, cash flow and capital spending,
the latest balance sheet, and the filing list with links. Each figure keeps
its form, period and filing date. Ratios (P/E, margin, growth, debt to
equity, free cash flow yield) are worked out here and labelled so. Funds and
non-US companies have no such filings; the page says so.

### 5. Sharia screen: the owner's criteria, shown in full
AAOIFI, DJIM and MSCI presets; the owner can change every limit, the
divisor (market value or total assets) and the excluded businesses.
Each test shows its formula, value, limit and result; a missing figure is
"can't tell", never a pass. Coins aren't screened (scholars differ). The
result is labelled "a screen, not a ruling" and goes into reports only when
the owner switches screening on.

### 6. News labels
Headlines are labelled confirmed (the company, a wire service or the SEC),
reported (a major outlet), unconfirmed (hedged words, questions or one
source) or opinion. The rules are simple and visible; the label says why.

### 7. Reports: facts first, then writing that is checked
A report is built in two steps. First an evidence pack: every fact with its
source and date (prices, indicators, filings, ratios, analyst counts, the
screen, labelled news) plus what couldn't be read. Then the AI model writes
the case for, neither way, the case against, risks and what isn't known, as
JSON, from that pack only. Any number in the writing that isn't in the pack
(allowing for rounding) is shown as a problem on the page. Without a model,
the facts are still shown.

### 8. Portfolio: entered by the owner, priced by ALFRED
Holdings are typed in or imported from a CSV (symbol and quantity; cost
and kind optional). ALFRED adds prices, value, share of the total, gain on
cost and a note when one holding is a quarter or more of what's priced. No
broker or exchange connection is made; there is nothing that can place an
order.

### 9. Honest lights
Twelve Data and SEC EDGAR join the Integrations page. Twelve Data reports
some errors inside a normal answer, so the client records those as
failures: the light is never green on a refused key.

## Consequences

- Charts for stocks need the owner's free Twelve Data key; crypto charts
  work without it. Free data is end of day for history and can be delayed.
- Calls are cached (history 6 hours, filings 24 hours, reports 1 hour) to
  stay inside free limits.
- An exchange read-only connection is left for a later decision about
  which exchange.
- No trade function exists in tools, routes or the page.
