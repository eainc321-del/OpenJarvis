# Alfred, personal edition: plan

> The modules here are now part of the phased roadmap in [`../ALFRED_MASTER_PLAN.md`](../ALFRED_MASTER_PLAN.md) (section 10). This file keeps the module notes and progress log.

The owner's own Alfred, on top of the family base install (ADR 0008). Everything here is a **module** that is off by default. The owner switches modules on in Settings → Modules, so family installs stay basic unless someone turns a module on. Data, keys and history stay on the owner's computer, like everything else.

Decisions so far (owner, 2026-12-17):
- Store: **Shopify**.
- Glucose monitor: **FreeStyle Libre**.
- Social posting: the owner's own account posts **automatically**. The uncle's peptide account needs the **owner's approval** for every post.
- Build order starts with **AI dropshipping**.

## Progress

- **M0 + M1 built (2026-12-17), see ADR 0011.** Modules page, Store page with a guided Shopify setup, Alfred's store tools by voice and chat, Approvals inbox (price changes, discount codes, marking orders shipped), first-wake store briefing, and pop-up alerts. Also built: stock changes, approving by voice, a daily briefing pop-up, and Claude as the default brain when a key is set. Still to come in M1, needing the owner's own accounts on their PC: customer email replies (Gmail), WhatsApp alerts and supplier messages, ad spend. Setup steps: [HOME_SETUP.md](HOME_SETUP.md).
- **M4 built (2026-12-17), see ADR 0012.** Markets page with a stock and crypto watchlist (crypto needs no key; stocks need a free Finnhub key), research on any symbol, price and big-move alerts, movers in the briefing, and Alfred's market tools by voice. Research only. Still to come: holdings, unusual-volume alerts, WhatsApp alerts.

## M0. Foundations (needed by every module)

- **Modules switchboard:** on/off per module, with each module's keys stored privately (the existing secrets file), plus a status light and a "test connection" button.
- **Alfred can use the modules while you talk.** Each module gives Alfred tools: "how's the store today?" calls the Shopify tool, for example. Tool use is much more reliable with Claude than with the free local model, so the modules are designed for Claude. The local model still works for plain chat.
- **Approvals inbox:** anything that changes the outside world goes here first (sending a customer email, changing a price, posting for the uncle's business). It's based on the existing approval store. You can approve by voice ("Hey Alfred, approve the refund reply") or with a click.
- **Briefings:** a scheduled morning briefing, and an on-demand one ("Hey Alfred, brief me"). Each module adds its section; Alfred reads it aloud after the greeting.
- **Alerts:** a Windows notification (and optionally WhatsApp) for things that can't wait, such as a high or low blood sugar or a stuck order.

## M1. AI dropshipping (Shopify), first

- **Connect:** a guided setup inside Alfred: create a small app in Shopify's Dev Dashboard and paste its client ID and secret (or an older `shpat_` token). It reads orders, products, stock and sales.
- **Store dashboard page:** today's and this week's sales, orders waiting to ship, refunds and returns, low stock, best sellers, and margin per product (once costs are entered).
- **Voice:** "How's the store?", "Anything I need to ship?", "What sold best this week?"
- **Actions, through approvals:**
  - draft replies to customer emails (Gmail connector);
  - change prices or stock;
  - create discount codes;
  - mark orders fulfilled with tracking numbers.
- **Morning briefing section:** orders to ship, overnight sales, problems (late shipments, refund requests, low stock).
- **Later in M1:** read-only ad spend and ROAS from Meta and TikTok ads; supplier follow-ups over WhatsApp.

## M2. Product research

- **Find products:** trending searches, TikTok and Meta ad libraries, and competitor stores (public Shopify product feeds).
- **Score them:** demand, competition, a margin estimate (supplier price + shipping + ad cost against a sensible retail price), and shipping risk.
- **Research reports:** "Hey Alfred, research posture correctors" gives a short, sourced report and a go or no-go call.
- **Shortlist:** saved candidates. One click turns a winner into a draft Shopify product, through approvals.

## M3. Social media: your account and your uncle's

- **Content studio:** post ideas, hooks, captions, scripts and short videos/images (Higgsfield, ElevenLabs), planned as a calendar.
- **Posting through one scheduling service** (Buffer or similar), so Alfred doesn't need its own approval from each platform: Instagram, TikTok, Facebook and YouTube Shorts.
- **Your account:** posts on its schedule automatically. You can still pause it or delete a post.
- **Your uncle's peptide account:** every post waits for your approval. A compliance check runs first and flags medical or health claims ("cures", "treats", dosing advice, before/after results), banned words and missing disclaimers. Peptide content is heavily restricted on Instagram, TikTok and Meta ads. The check lowers the risk of removed posts and bans, but it isn't legal advice.
- **Weekly report:** what was posted, follower growth and the best posts, read by voice on request.

## M4. Stocks and crypto research

- **Watchlist:** stocks, ETFs and coins.
- **Daily briefing section:** moves, news, earnings dates and unusual volume.
- **Alerts:** price levels and big moves (Windows notification, optionally WhatsApp).
- **Deep research on request:** "Hey Alfred, research Nvidia" gives a summary of filings, news, valuation and risks, with sources.
- **Holdings:** optional read-only portfolio tracking from an exchange or brokerage key.
- **Research only.** It never buys or sells, and it isn't financial advice.

## M5. Blood sugar (FreeStyle Libre)

- **Readings** through LibreLinkUp, Abbott's follower-sharing app, the same route other home tools use. Setup: in the Libre app, share with a LibreLinkUp account, then sign in to that account in Alfred. It's **unofficial**: Abbott offers no public API, so it could break if Abbott changes things.
- **Glucose page:** the current reading and trend arrow, the day's graph, time in range, and patterns (overnight lows, post-meal spikes).
- **Voice:** "Hey Alfred, what's my sugar?" Food notes are logged by voice.
- **Alerts:** your own high and low limits, with repeat alerts if a reading stays out of range.
- **Safety:** this is a convenience view, not a medical device. Your Libre app's own alarms stay the safety net, and Alfred never gives insulin or dosing advice.

## Order and what's needed from the owner

| Step | Needs from you |
|---|---|
| M0 + M1 | A Shopify app's client ID and secret (guided setup); an Anthropic API key recommended |
| M2 | Nothing extra at first; ad-library access later |
| M3 | A Buffer (or similar) account with your and your uncle's social accounts connected; Higgsfield and ElevenLabs keys for media |
| M4 | Your watchlist; free market-data keys (guided) |
| M5 | A LibreLinkUp account linked from your Libre app |

The modules run on the owner's computer. Briefings and alerts work while the PC is on. Phone access can come later (Phase 4 of the master plan: remote access).
