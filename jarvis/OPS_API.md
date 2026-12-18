# The read-only ALFRED API (contract v1)

ALFRED's **Operations** module reads a business's own system (an order and
dispatch dashboard, a stock tracker, a CRM) through a small read-only API that
the business's developer adds to their app. This page is the exact contract
ALFRED expects. It is written for any business; nothing here is specific to
one company.

ALFRED never needs the app's login, the database password, or hosting access.
It holds one revocable key and only ever makes `GET` requests.

## Address and key

- Base URL, for example `https://www.example.com/api/alfred/v1`. HTTPS only.
  ALFRED refuses addresses that point inside a private network and never
  follows redirects (so the key cannot be carried elsewhere).
- Every request carries `Authorization: Bearer <key>`.
- Store only a SHA-256 hash of the key. Show the key once, when it is created.
  Give it a recognisable prefix (for example `biz_live_...`) so a leak is easy
  to spot. Let the owner revoke it and see when it was last used.
- The owner types the key into ALFRED on their own PC, where it is kept in the
  operating system's credential vault. It never goes into chats, email, logs
  or Git.

## Rules

| Rule | Detail |
| --- | --- |
| Read-only | Only `GET`. Any other method answers `405`. If the database allows it, serve these routes through a role that has `SELECT` only. |
| Scopes | `ops:read` (orders, dispatch, stock, pipeline, inquiries, alerts, changes), `money:read` (amounts owed), `cost:read` (supplier cost and margin, off by default), `pii:read` (customer names and contact details, off by default). A route outside the key's scopes answers `403`. |
| Privacy by default | Customers are referred to by **order number** (and city at most). No names, phone numbers, emails, street addresses or message text without `pii:read`. No supplier names or costs without `cost:read`. |
| Money | Integer **cents** (`owedCents`, `totalCents`), plus a `currency` code (for example `"CAD"`). |
| Times | ISO 8601 with offset (`2026-12-18T09:30:00-05:00`). Dates as `YYYY-MM-DD` in the business's own time zone. |
| Every answer | A JSON object with `generatedAt`. `Cache-Control: no-store`. |
| Limits | About 60 requests a minute per key; answer `429` beyond that. ALFRED checks about every 15 minutes. |
| Errors | `401` bad or revoked key, `403` scope missing, `404` route not built yet, `429` slow down. ALFRED shows each one plainly and keeps working with the routes that answer. |
| Audit | Log each call (key name, route, time, status). Don't log response bodies. |

## Endpoints

Fields marked *optional* may be left out or `null`. ALFRED ignores fields it
doesn't know, so you can add more.

### `GET /summary` (ops:read)

A one-call snapshot.

```json
{
  "generatedAt": "2026-12-18T09:30:00-05:00",
  "currency": "CAD",
  "orders": {"today": 3, "thisWeek": 11},
  "deliveries": {"today": 2, "tomorrow": 4},
  "inquiriesUnanswered": 2,
  "alertsOpen": 1,
  "stockByYard": [{"yard": "North yard", "available": 14}],
  "owedCents": 1250000
}
```

`owedCents` is `null` when the key has no `money:read`.

### `GET /orders?status=&since=` (ops:read)

`status` and `since` (a date) are optional filters.

```json
{
  "generatedAt": "...",
  "orders": [
    {
      "number": "1042",
      "status": "booked",
      "style": "20ft one-trip",
      "quantity": 1,
      "yard": "North yard",
      "bookedAt": "2026-12-15T14:02:00-05:00",
      "deliveryDate": "2026-12-19",
      "delivered": false,
      "closed": false,
      "city": "Brampton",
      "totalCents": 450000
    }
  ]
}
```

`deliveryDate`, `city` and `totalCents` are optional (`totalCents` only with
`money:read`).

### `GET /dispatch?date=YYYY-MM-DD` (ops:read)

The runs for that day (default: today), plus any earlier runs not marked
delivered.

```json
{
  "generatedAt": "...",
  "date": "2026-12-19",
  "runs": [
    {
      "date": "2026-12-19",
      "driver": "Truck 1",
      "slot": "AM",
      "orders": ["1042"],
      "confirmed": true,
      "delivered": false
    }
  ],
  "pastDue": []
}
```

`confirmed` is the customer's day-before "YES". `slot` is `"AM"`, `"PM"` or
optional. `pastDue` uses the same shape.

### `GET /stock` (ops:read)

```json
{
  "generatedAt": "...",
  "items": [
    {
      "yard": "North yard",
      "style": "40ft high cube",
      "count": 6,
      "depotCount": 5,
      "depotReportedAt": "2026-12-17",
      "difference": 1,
      "oversold": false
    }
  ]
}
```

`count` is what the business's system shows; `depotCount`,
`depotReportedAt` and `difference` are optional (from the depot's own report).
`oversold` is true when more are sold than available.

### `GET /pipeline` (ops:read)

Stock on its way.

```json
{
  "generatedAt": "...",
  "items": [
    {"style": "20ft one-trip", "quantity": 8, "eta": "2027-01-06", "stage": "on the water", "mode": "boat"}
  ]
}
```

### `GET /inquiries?unanswered=true` (ops:read)

```json
{
  "generatedAt": "...",
  "items": [
    {"id": "inq_81", "channel": "website", "receivedAt": "2026-12-18T07:55:00-05:00", "answered": false}
  ]
}
```

No message text without `pii:read`.

### `GET /alerts` (ops:read)

The business system's own open alerts.

```json
{
  "generatedAt": "...",
  "items": [
    {"id": "al_9", "type": "stock", "severity": "high", "createdAt": "...", "order": "1042", "message": "Sold 3, depot shows 2"}
  ]
}
```

`severity` is `"high"`, `"medium"` or `"low"`. `order` is optional. Keep
`message` free of personal details.

### `GET /money/owed` (money:read)

```json
{
  "generatedAt": "...",
  "currency": "CAD",
  "items": [
    {
      "order": "1042",
      "owedCents": 450000,
      "deliveredAt": "2026-12-09",
      "daysSinceDelivery": 9,
      "invoiceId": "inv_123",
      "invoiceStatus": "unpaid",
      "invoiceTotalCents": 450000,
      "orderTotalCents": 450000,
      "mismatch": false
    }
  ]
}
```

Everything after `owedCents` is optional. `mismatch` is true when the invoice
total and the order total differ.

### `GET /changes?since=ISO8601` (ops:read, optional)

What changed since the last check, newest first.

```json
{
  "generatedAt": "...",
  "items": [
    {"at": "2026-12-18T09:12:00-05:00", "type": "payment", "order": "1042", "text": "Paid in full"}
  ]
}
```

## Testing

Build against a preview deployment first. ALFRED's own tests use a fake server
that follows this page (`tests/personal/fake_ops_api.py`); if your answers
match the examples above, ALFRED will read them.

## What ALFRED does with it

Reads only. It shows a daily picture (orders, deliveries, stock by yard, money
owed, inquiries), answers questions by voice, adds the business to the morning
briefing, and raises alerts for oversold stock, money owed too long, inquiries
waiting too long, tomorrow's deliveries not yet confirmed and runs past their
date. Any action that would reach a customer is drafted into ALFRED's
Approvals and needs the owner's yes. See ADR 0017.
