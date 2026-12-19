# ADR 0019: WhatsApp chat exports and content research

- Status: Accepted
- Date: 2026-12-19
- Phase: F (ALFRED master plan)

## Context

Phase F adds two departments. WhatsApp: read the owner's business chats
(partners, suppliers, customers) and pull out what matters: decisions,
promises, dates, disagreements, questions waiting, and supplier quotes to
compare with email quotes, store prices and sales. Content: research what
works on YouTube, keep brand profiles for three divisions (fitness,
research peptides, dropshipping), write original scripts, check them, and
plan them in a library and calendar. Peptide content must pass a rules
check **and** a named person's review before it can be approved.

The owner asked for no paid services without approval, no unofficial
automation, nothing invented shown as live, and no copying of other
people's content.

## Decisions

### 1. WhatsApp: exports only
ALFRED never logs in to WhatsApp, never links a device and never sends a
message. The owner exports a chat from the phone ("Export chat", without
media) and imports the `.txt` or `.zip` on the WhatsApp page. Unofficial
libraries that drive WhatsApp Web break WhatsApp's terms and can get the
number banned; they are rejected. The WhatsApp Business Cloud API stays a
later option for a separate supplier number, on the owner's decision.

- `whatsapp/parse.py` reads Android and iPhone formats, 12 and 24 hour
  times, day-month and month-day dates (guessed from the chat, changeable
  in Settings), system lines, media placeholders, deleted and edited
  messages. Files over 30 MB are refused.
- Re-importing the same chat merges: messages already stored are kept,
  new ones are added, and notes keep pointing at the right message.
- Chats are stored encrypted (Fernet, key in the credential store) in the
  workspace's own folder, like email (ADR 0016). **Erase** removes them.

### 2. What's in a chat: rules first, AI checked against the words
Quotes (price, minimum order, lead time, shipping), dates and questions
waiting for an answer come from fixed rules. Decisions, promises and
disagreements come from the AI model, which gets numbered messages as data
and must quote the message it used. A note is kept only if its quote is
really in that message; the page says how many were left out. Every note
links back to its message and says whether it came from a rule or the AI.

### 3. Supplier comparison
Quotes from WhatsApp and from email (ADR 0016) are shown together per
product. Landed cost = unit price plus shipping per unit (shipping for the
whole order is spread over the minimum order); cash needed = landed cost x
minimum order. When a supplier's later message only changes the price, the
earlier terms from the same supplier are carried forward and marked with
`*`. Only quotes with a minimum order compete for "lowest". With a store
connected, the store's price and recent units sold are shown beside them.
Taxes and duties aren't included and the page says so.

### 4. Reply drafts the owner sends
The AI drafts a reply from what the owner wants to say and the recent
chat. Any number in the draft that isn't in the instruction or the chat is
flagged. The page offers **Copy** only.

### 5. Content research: YouTube Data API with a quota guard
Search (100 units) and video details (1 unit) use the owner's free YouTube
Data API key. ALFRED counts units per Pacific day and stops at 9,500 of the
10,000 daily units. Every number shows where it was read and when ("YouTube
API, 2026-12-19") or "typed in by you". TikTok and Instagram don't let apps
read public feeds, so videos found there are added by hand; assisted
browsing of TikTok Creative Center and Meta Ad Library is planned for later.

### 6. Analysis without watching
The AI reads a video's title, description, tags, numbers and the owner's
notes, and fills hook, structure, audience, editing, length, call to
action, why it works and what to try. Anything not in the text is "Not in
the text". The page says ALFRED didn't watch the video.

### 7. A transparent opportunity score
Five parts with fixed weights: views against followers 30%, views per day
20%, engagement per view 20%, how new 10%, fit with the brand's topics 20%.
Each part shows its value and how it was worked out; a missing part is
shown as not read and the rest are re-weighted. It is labelled "not a
prediction".

### 8. Original scripts and a copy check
Scripts (hooks, beats, filming notes, caption, up to 8 hashtags, call to
action) are written for the brand from the owner's idea, using what works
in a video only as a pattern. A copy check compares every run of 8 words
with the source video's text; a match blocks submission.

### 9. Regulated brands: rules check, then a person
`content/compliance.py` blocks medical claims, disease words, doses, how
to take it and human use, and warns on drug comparisons, body claims,
before/after, guarantees and income claims. The research-use note is
required for regulated brands and isn't itself flagged. A post for a
regulated brand (research peptides always) can only be approved through
the Approvals inbox with a reviewer's name; editing it afterwards sends it
back to draft. The rules are a first pass, not legal advice, and say so.

### 10. ALFRED never posts
Library states: idea, draft, in review, approved, scheduled, posted.
Scheduling is the owner's plan; the owner publishes and marks it posted.
Instagram and TikTok insights for the owner's own accounts come from CSV
exports until the owner decides on their APIs. A scheduler such as Buffer
is left for later.

## Consequences

- WhatsApp needs no key or account; content research needs a free YouTube
  key. Nothing paid is switched on.
- Insight from chats is only as fresh as the last export.
- Peptide posts take a human step every time, by design.
- WhatsApp Business API, Instagram/TikTok APIs, assisted browsing and a
  scheduler are listed on the Integrations page as planned for later.
