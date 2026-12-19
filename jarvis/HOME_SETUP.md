# Setting up your own Alfred at home

A checklist for your own Windows PC. It takes about 45 minutes, most of it waiting for downloads. Do the steps in order.

## Before you start, have these ready

- [ ] **Alfred-Windows.zip** (the file from this chat), saved on your PC.
- [ ] **An Anthropic API key**, so Alfred thinks with Claude. Get one at console.anthropic.com → API keys, and add some credit under Billing. It starts with `sk-ant-`.
- [ ] **An ElevenLabs API key**, for the Butler voice. Get one at elevenlabs.io → your profile → API keys.
- [ ] **Your Shopify login**, as the store owner.

Keep the keys somewhere safe. Don't paste them into chats or messages: each one goes into Alfred only, on your PC.

## 1. Install Alfred (about 30 minutes)

1. Right-click **Alfred-Windows.zip** → **Extract All…**, then open the **Alfred** folder.
2. Double-click **Install Alfred.cmd**. If Windows warns you, click **More info → Run anyway**.
3. When it asks for an **Anthropic API key**, paste it and press Enter. With the key saved, Alfred uses Claude Opus automatically.
4. When it's done, Alfred opens. Type your name.
5. Go to **Assistant → Voice**, paste the **ElevenLabs key**, click **Save key**, then **Save**.

Check: say **"Hey Alfred"**. He should chime, open, greet you and listen. If Windows asks about the microphone, click **Yes**.

## 2. Connect your Shopify store (about 10 minutes)

Your shop gets its own **business workspace**, kept apart from your private **Personal** one. Each business has its own keys, approvals and settings.

1. Click the workspace name at the top left (it says **Personal**) → **New business workspace**. Name it after your store and click **Create**. ALFRED switches to it.
2. Open **Settings → Modules** and switch **Store** on. Alfred takes you to the Store page with the steps on screen.
3. In your Shopify admin, go to **Settings → Apps → Develop apps** and choose **Build apps in Dev Dashboard**.
4. Click **Create app**, and name it **Alfred**.
5. On the app's **Versions** page, create a version. Add the access scopes Alfred lists: use its **Copy the list** button, then paste. Click **Release**.
6. Click **Install app**, choose your store, and approve.
7. On the app's **Settings** page, copy the **Client ID** and **Client secret**.
8. Back in Alfred, type your store address (the part before `.myshopify.com`), paste the Client ID and secret, and click **Connect**.

Check: the Store page fills with today's sales, orders to ship, stock and margins.

If it says "the app and the store must be in the same Shopify organization", create the app from the store's own admin (step 3), not from a separate partner account.

**Tip:** to see profit, add a **Cost per item** to each product in Shopify (Products → a product → Pricing). Alfred shows "No cost set" until you do.

## 3. Switch on the extras (2 minutes)

- [ ] **Settings → Modules → Allow pop-ups**, so alerts appear on your screen even when Alfred is in the background.
- [ ] **Store → Store settings:** choose when you get your **daily briefing pop-up** (8:00 am to start with), and at what stock level to warn you.
- [ ] **Inbox → Notifications:** choose how loudly each kind of alert reaches you, set **quiet hours** (for example 22:00 to 07:00: only critical alerts pop up then), and a daily pop-up limit.
- [ ] **Settings → Integrations:** every service ALFRED uses, with a light that turns green only after a real call worked. Click **Check** to test one now.

## 4. Stocks and crypto (5 minutes)

1. Switch to your **Personal** workspace (top left). Markets lives there, never in a business workspace.
2. **Settings → Modules → Stocks and crypto:** switch it on. Alfred opens the Markets page.
3. Crypto works straight away. For stocks, sign up free at **finnhub.io/register**, copy the API key from your dashboard, paste it on the Markets page and click **Save**.
4. Add what you follow: type "AAPL", "Bitcoin" or "SOL" and click **Add**, or tell Alfred "add Nvidia to my watchlist".
5. Optional: add price alerts ("let me know if Bitcoin goes below 40,000"), and set how big a daily move should pop up (5% to start).

6. **Charts for stocks, funds and currencies (free):** sign up at **twelvedata.com/register** (the free plan is for personal use), copy the API key, and paste it in **Markets → Research settings**. Crypto charts work without it.
7. **Company accounts (free):** in **Research settings**, enter the contact email the SEC asks programs to give. It's sent only to sec.gov.
8. Optional: **Sharia screening.** Switch it on in Research settings, pick a standard (AAOIFI, DJIM or MSCI) and change any limit you want. Each test is shown with its figures.
9. Optional: **Portfolio.** Type in what you hold, or import a CSV with a symbol column and a quantity column (cost per unit optional). Alfred adds prices; he can't buy or sell anything.

Click a name on the watchlist for its chart (3 months to 5 years, with 50- and 200-day averages, RSI and MACD), company accounts, Sharia screen, labelled news, and a written report with its sources. Indices and commodities are followed through a fund that tracks them: "S&P 500" becomes SPY, "gold" becomes GLD.

Try: "How's my watchlist doing?", "Tell me about Nvidia: what are analysts saying?", "Why is Solana down today?", "Write me a report on Microsoft", "What's Apple's RSI?", "Does it pass my Sharia screen?", "How's my portfolio split?"

It's research only: Alfred won't trade, and he won't tell you what to buy or sell.

## 5. Your day: goals, plan, briefings (5 minutes)

1. **Operate → Today and goals:** add a few goals and when they're for (today, this week, this quarter…). Or say "Alfred, add a goal to…".
2. Set when the **morning** and **evening** briefings pop up, and the day for the **weekly review**.
3. Ask "What should I do today?". Alfred gives a ranked list with the reason and source for each. Ask again later and he tells you what changed.
4. **Memory:** Alfred remembers only what you ask him to ("remember that my supplier ships on Tuesdays"). You can search, edit and delete it there. He refuses to store passwords, keys or card numbers.
5. **Settings → AI costs:** set a daily and monthly limit (start with $3 and $40). If you have a local model (Ollama), pick it under "When a limit is reached" so Alfred keeps working for free; otherwise he pauses and asks.

### Optional: Google Calendar (read-only, 10 minutes)

1. Go to **console.cloud.google.com**, create a project (free), and enable the **Google Calendar API**.
2. **APIs & Services → OAuth consent screen:** External, add yourself as a test user.
3. **Credentials → Create credentials → OAuth client ID → Desktop app.** Copy the client ID and secret.
4. In Alfred (Personal workspace): **Today and goals → Google Calendar**, paste both, click **Connect (read-only)** and approve in the Google tab.

Alfred only asks to *read* your calendar; he can't add, change or delete events.

## 6. Health: glucose from your FreeStyle Libre (10 minutes)

ALFRED only **reads** your glucose. He is not a medical device, never gives insulin doses, and his alerts are a backup: keep your Libre app's own alarms switched on.

**LibreLinkUp (recommended, current reading every minute or so)**

1. On your phone, install **LibreLinkUp** (the follower app, not the Libre app) and create an account with an email you'll use for ALFRED.
2. In your **FreeStyle Libre app**: menu → **Connected apps → LibreLinkUp → Add connection**, and invite that email.
3. Open LibreLinkUp, accept the invitation and accept its terms. Check you can see your reading there.
4. In ALFRED, switch to **Personal**, then **Settings → Modules → Health**: switch it on. The Health page opens.
5. Choose **LibreLinkUp**, enter that email and password and your region, click **Connect**. Your reading and how old it is show at the top.

The password is kept in Windows Credential Manager. LibreLinkUp is not an official API: if Abbott changes it, the Health page says "disconnected" and your Libre app keeps working as normal.

**Optional: Nightscout.** If you already run Nightscout, choose it instead, paste its https address and a **read-only** token (Admin tools → Subjects → add one with the "readable" role).

**Optional: older history.** On **libreview.com** → Glucose History → **Download glucose data**, then on the Health page click **Import LibreView CSV**. Re-importing the same file adds nothing twice.

**Private health questions.** By default health questions go to a local model, not the cloud. Install **Ollama** (ollama.com), run `ollama pull llama3.1`, then pick it under **Health → Settings → Privacy**. You can switch health questions to Claude there if you prefer.

Ask your diabetes team which target range to use; the default is 3.9 to 10.0 mmol/L and you can change it under **Health → Settings**.

Try: "What's my sugar?", "How was my time in range this week?", "How was training this week?", "Log 45 grams of carbs for lunch", "Log boxing, 60 minutes".

## 7. Email: customer and supplier mail (10 minutes)

ALFRED **reads** your shop's mailbox, sorts it, tells you what's waiting and overdue, and writes replies from your real order data. **Nothing is sent unless you approve it.** He never marks, moves or deletes your mail.

1. Make an **app password** for the mailbox (not your normal password):
   - **Gmail:** turn on 2-Step Verification, then go to **myaccount.google.com/apppasswords**, name it "ALFRED", and copy the 16-letter password.
   - **Outlook / Hotmail:** account.microsoft.com → Security → Advanced security options → **App passwords**.
   - **iCloud or Zoho:** their account security page → **App-specific password**.
2. In ALFRED, switch to your business workspace → **Settings → Modules → Email**: switch it on. The Email page opens.
3. Pick your provider, enter the email address and the app password, click **Connect**. For another provider, choose **Other** and enter its IMAP and SMTP servers.
4. Open **Email → Settings** and fill in:
   - your **signature** and a few lines on your **brand voice** (how you talk to customers);
   - your **policies**: shipping times, returns, refunds. Drafts only promise what's written here or in the order;
   - your **suppliers'** email addresses, so their quotes land in **Supplier quotes**;
   - for each category, the **automation level**: 1 sort only, 2 draft for my approval (default), 3 send routine delivery updates by itself (only for delivery questions with real tracking).

Refunds, complaints, urgent and partnership emails **always** wait for your approval. Every draft is checked: if it mentions a number, date or tracking code that isn't in the order, it's highlighted and can't be sent until you fix it.

To remove everything: **Email → Settings → Erase ALFRED's copy** (type ERASE). You can also delete the app password from your Google or Microsoft account at any time.

## 8. More stores, real profit (5 minutes)

- **Another store:** on the Store page, under **Stores in this workspace**, click **Add another store** and connect it the same way as in step 2. A switcher appears at the top of the Store page.
- **Net profit:** add **Cost per item** to your products (step 2 tip). Profit is labelled **incomplete** while a cost is missing, and says which.
- **Shopify fees and payouts:** add the `read_shopify_payments_payouts` scope to your Alfred app's version (step 2, point 5), release it, and click **Update** in Shopify admin.
- **Ad spend:** enter what you spent per day and store under **Store → Ad spend** (Meta and TikTok connections come later).
- **Compare stores:** with two or more stores, the Store page shows them side by side, week over week.

## 9. Operations: your business's own system (when your developer is ready)

If your business runs on its own software (orders, dispatch, stock, invoices), ALFRED can **read** it and tell you what needs attention. He can't change anything in it.

1. Give your developer **`jarvis/OPS_API.md`** from this project. They add the read-only endpoints it describes to your system (about 1–2 days of work) and make you a **read-only API key**. Decide with them whether ALFRED may see customer details (`pii:read`) and costs and margins (`cost:read`).
2. Your developer hands you the key **in person or through a password manager**, never by email or chat.
3. In ALFRED, business workspace → **Settings → Modules → Operations**: switch it on. Enter a name, the API address (it must start with `https://`) and the key, click **Connect**.
4. Under **Alert settings**, choose after how many days unpaid money is flagged, from what amount, how many hours an inquiry may wait, and by what time tomorrow's deliveries should be confirmed.

Try: "What's on today?", "Which deliveries are tomorrow?", "Who owes us money?", "What stock is oversold?", "Any inquiries waiting?".

## 10. WhatsApp chats (5 minutes per chat)

ALFRED never connects to WhatsApp and never sends a message. You export a chat and import it.

1. On your phone, open the chat. **Android:** tap the three dots → **More** → **Export chat** → **Without media**. **iPhone:** tap the contact or group name → **Export Chat** → **Without Media**. Send the file to yourself (email or save to Files/Drive) and put it on your PC.
2. In ALFRED: **Modules → WhatsApp**, switch it on. On the **WhatsApp** page, pick what kind of chat it is (partner, supplier, customer, other) and click **Choose export**. A `.txt` or `.zip` works.
3. Pick **You are** (your name in the chat). For a supplier, type the product so its quotes are compared.
4. Click **Read with AI** for decisions, promises and disagreements. Quotes, dates and questions waiting are found without AI.
5. Export again whenever you want it up to date: ALFRED adds only the new messages.

If dates look wrong (3 April read as 4 March), change **Settings → Dates in your exports**. To remove everything: **Settings → Erase** (type ERASE).

Try: "What's waiting for me in WhatsApp?", "Compare the quotes for [product]", "Draft a reply to Li agreeing to 500 at 6.95".

## 11. Content: research, scripts, calendar (10 minutes)

1. **Modules → Content**, switch it on. On the **Content** page, **Brands and keys**: add your brands from the presets (fitness, research peptides, dropshipping) and set their topics. Research peptides is always **regulated**.
2. **YouTube key (free):** go to console.cloud.google.com, create a project, open **APIs & Services → Library**, enable **YouTube Data API v3**, then **Credentials → Create credentials → API key**. Click **Restrict key** and allow only YouTube Data API v3. Paste it under **Brands and keys → YouTube Data API key**. It's free for 10,000 units a day; ALFRED stops at 9,500. A search costs about 100.
3. **Research:** search a topic; each video gets an opportunity score with its working. Videos from TikTok or Instagram: **Add a video you found** and type the numbers you see.
4. **Write my own version** turns a video's pattern or your idea into an original script with filming notes, caption and hashtags. **Library** holds it; **Calendar** shows what's planned.
5. **Your own results:** export your Instagram or TikTok insights as CSV and import them under **My results**.
6. **Peptide posts:** they must pass **Rules check** and then be approved in **Approvals** with the reviewer's name. ALFRED never posts anything: you publish it, then mark it posted.

## 12. Background checks and phone alerts (10 minutes)

ALFRED checks your shops, email, markets and glucose on its own while it's running on your PC. **Settings → Background** shows each check, how often it runs, its daily limit and when it last ran. You can change those, switch a check off or run it now.

**Alerts on your phone (free):**

1. Install the **ntfy** app on your phone (App Store or Google Play).
2. In ALFRED, **Background → Phone notifications**, switch on **Send alerts to my phone**. ALFRED makes a private topic: press **Copy**.
3. In the ntfy app, press **+**, paste the topic, and subscribe.
4. Press **Send a test**. It should arrive in a few seconds.

By default a message says only what kind of alert it is ("Store alert. Open ALFRED for details."), and only while you're away from the PC. Health alerts never say more. Anyone with the topic can read the messages, so keep it private; **Make a new topic** if it leaks.

**While the PC is off (optional, costs money):** a small server of your own (about $5 to $25 a month) can keep chosen checks running. It's not set up for you: renting one is your decision. The steps are in `deploy/worker/README.md` in the ALFRED folder. Then **Background → Cloud worker**: paste its address and pairing code, tick what it should check, and **Send settings**. Integrations then shows **Checked 24/7** next to those services.

## 13. Try it

Say "Hey Alfred", then:

- "How's the store doing today?"
- "Which orders still need shipping?"
- "What's my margin on [a product]?"
- "Put [a product] up to [price]." Then: "Yes, approve it."
- "I restocked [a product], set it to 40." Then approve it in **Approvals**, or say "approve it".
- "Order 1042 shipped with YunExpress, tracking YT123." The customer gets Shopify's shipping email once you approve.
- "What should I do today?" / "Give me my evening briefing." / "Remember that…"
- "Any emails waiting?" / "Draft a reply to the latest delivery question." / "Compare my stores this week."

Nothing in your shop changes until you approve it, either on the **Approvals** page or by saying "yes, approve it" straight after Alfred asks. On the Approvals page you can also **Change** the details first (for example a different price) or put it off **Later**. Approvals from every workspace show there, labelled.

ALFRED uses the tools of the workspace you're in: switch to your business to talk about the shop, and to Personal for markets and health.

The first "Hey Alfred" each day starts with your store briefing.

## 14. Your AI workforce

**Operate → Workforce** shows ALFRED and each department working in this
workspace: what it does, its tools, what it may do on its own, what it asks
you first and what it never does, its AI cost and how it's been doing.

- **Edit** to give it a name, a colour, a note on how you want it to work and
  a monthly AI budget.
- **Give it a task** ("Which orders are late?"). It uses only its own tools
  and reports back. Anything that would change something still waits in
  Approvals. ALFRED can hand work to departments the same way while you chat.

When you make a new business on **Workspaces**, pick what kind it is (online
store, containers, online finance, education, research peptides) to switch
the right modules on.

## 15. Sharing a business with family (optional, costs money)

Your ALFRED stays private. To work on a business together, you can run a
second, shared ALFRED on a server of your own (about $5 to $25 a month), with
Google sign-in and a role for each person. It never holds your Personal
workspace or health data. Nothing is set up for you; the steps are in
`deploy/hosted/README.md`, and **Settings → Sharing** explains it.

## Where your keys are kept

On Windows, your keys (Anthropic, ElevenLabs, Shopify, Finnhub, Twelve Data, LibreLinkUp, email app passwords, the Operations key, the YouTube key, the phone alerts topic, the worker's pairing code) are kept in **Windows Credential Manager**, not in a plain file. You can see them in **Control Panel → Credential Manager → Windows Credentials**, listed as `ALFRED/...`. Each workspace has its own. **Settings → Workspaces** shows where each workspace's keys are kept.

## If something's wrong

- Logs are in `%USERPROFILE%\.openjarvis\logs`. Send me `server.log` and `wake.log`.
- **"Shopify refused the key"** or **"missing some access":** in the Dev Dashboard, check the version has every scope from Alfred's list. Release it again, then click **Update** on the app's page in Shopify admin.
- **Answers feel slow or vague:** check that Claude is the model in use. In Chat, press **Ctrl+K** and pick **claude-opus-5-5**.

## Coming later (needs you at your PC)

- **A WhatsApp Business number for suppliers:** optional, through Meta's official Business API, only if you decide to.
- **Instagram and TikTok insights directly, assisted browsing of TikTok Creative Center and Meta Ad Library, a posting scheduler:** later; use CSV exports and typed-in numbers until then.
- **Ad spend from Meta and TikTok directly:** needs their app review; enter it by hand until then.
- **A cloud worker for checks while the PC is off:** built, but you rent the server yourself (see section 12).

Next: the AI workforce page and sharing workspaces with family (Phase H).
