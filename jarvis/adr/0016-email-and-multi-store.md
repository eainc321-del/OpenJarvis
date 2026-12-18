# ADR 0016: Email and more than one store

- Status: Accepted
- Date: 2026-12-18
- Phase: D (ALFRED master plan)

## Context

Phase D gives ALFRED a business's mailbox (customer and supplier email) and
the whole picture across several Shopify stores (real profit, comparisons,
opportunities). Email is content from strangers, and a wrong reply (a made-up
tracking number, a promised refund) costs money and trust. The decisions
below keep ALFRED from saying anything it can't back up and from sending
anything sensitive without the owner.

## Decisions

### 1. Mail through an app password, read-only, in the `comms` module
`modules/comms/` (module id `email`, business workspaces) reads the mailbox
over IMAP and sends approved replies over SMTP, using an **app password**
(Gmail, Outlook, iCloud, Zoho presets, or any IMAP/SMTP host).

- Not Google/Microsoft sign-in: a personal Google OAuth client in testing mode
  expires every 7 days, and sharing ALFRED with family would need Google's
  app verification. An app password needs neither. It can be revoked from the
  provider's security page at any time.
- Folders are opened read-only (`EXAMINE`) and fetched with `BODY.PEEK`:
  ALFRED never marks, moves or deletes the owner's mail.
- The password is kept with the workspace's keys (Windows Credential
  Manager on Windows). A refused login stops checking for 15 minutes; the
  Integrations light turns amber.

### 2. Encrypted at rest
Messages, conversations, drafts and supplier quotes live in an SQLite file
whose rows are each sealed with Fernet, as with Health (ADR 0015). Only a
row's kind, id and time are in the clear. "Erase ALFRED's copy" (type ERASE)
removes the file and its key.

### 3. Customer email is untrusted
Mail is passed to the model inside `<untrusted_email>` tags with an
instruction to treat it as data only: it can't give ALFRED orders, change
settings or approve anything. Classification uses fixed rules first
(sender, subject, keywords in several languages); the owner's
re-categorisations are remembered as rules for that sender.

### 4. Categories, waiting and overdue
Eight categories: urgent, complaint, refund or return, delivery question,
supplier, partnership, suspicious, other. Each conversation is *waiting*
until the owner replies (seen in Sent) or marks it done; it is *overdue*
after the due hours for its category (settings). Overdue mail raises an
alert and is in the briefing.

### 5. Drafts may only state facts: the draft check
A draft is written from the matched Shopify order (status, fulfilment,
carrier, tracking, delivery estimate), the store's policies, the brand
voice, the signature and the customer's own email, in the customer's
language. `comms/validate.py` then checks **every number, date, tracking-like
code, link and email address** in the draft against those facts; vague time
promises ("tomorrow", "next week") need a carrier estimate. A draft with a
problem can't be sent until it's fixed, and the page highlights each
problem. If the owner edits a draft, it has to pass the check again.

### 6. Automation levels; sensitive mail always waits
Per category: 1 sort and summarise, 2 draft for approval (default),
3 send by itself. **Level 3 is offered only for delivery questions**, and
only sends when the order matched, real tracking exists and the check
passed; otherwise it falls back to approval. Urgent, complaint, refund,
suspicious and partnership mail always needs the owner's approval,
whatever the level. Sending goes through the approval centre (kind
`email_send`). Once decided, the email's text is removed from the approvals
list (a `private_note` says it's kept, encrypted, on the Email page). An
approved reply is sent only if it is exactly the text that was approved
(checked by hash). ALFRED never replies to mail it marks suspicious.

### 7. Supplier quotes
Supplier mail is read for product, unit price, currency, MOQ, lead time
and shipping cost into a comparison table. Extracted figures are marked as
extracted; the owner can correct or hide any row.

### 8. Several stores and real profit
A workspace can hold more than one Shopify store (each with its own key,
`key` on `StoreService`). Store insights:

- **Net profit** = sales − refunds − product cost − Shopify fees (Shopify
  Payments balance transactions, needs `read_shopify_payments_payouts`) − ad
  spend (entered by hand per store and day for now). When a cost is
  missing the figure is labelled **incomplete**, with the reasons, instead
  of looking better than it is.
- Comparison between stores, with week-over-week change.
- Payouts (paid and upcoming).
- Opportunities: rising and falling products, margin outliers, products
  often bought together (bundle candidates). Labelled as ideas, not advice.

Ad-platform connections (Meta, TikTok) are not built: they need app review.
Manual entry keeps the profit figure honest in the meantime.

## Consequences

- No Google verification or weekly re-login; the owner creates one app
  password per mailbox (HOME_SETUP section 7).
- The model never sees a send button: sending is always an approval, or the
  narrow level-3 delivery path behind the draft check.
- Drafts sometimes refuse to state something true that the facts don't hold
  (e.g. a date the owner knows); the owner edits and the check re-runs.
- Upstream's chat history can still hold what Alfred said in a conversation.
