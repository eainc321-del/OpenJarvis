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

1. In Alfred, open **Settings → Modules** and switch **Store** on. Alfred takes you to the Store page with the steps on screen.
2. In your Shopify admin, go to **Settings → Apps → Develop apps** and choose **Build apps in Dev Dashboard**.
3. Click **Create app**, and name it **Alfred**.
4. On the app's **Versions** page, create a version. Add the access scopes Alfred lists: use its **Copy the list** button, then paste. Click **Release**.
5. Click **Install app**, choose your store, and approve.
6. On the app's **Settings** page, copy the **Client ID** and **Client secret**.
7. Back in Alfred, type your store address (the part before `.myshopify.com`), paste the Client ID and secret, and click **Connect**.

Check: the Store page fills with today's sales, orders to ship, stock and margins.

If it says "the app and the store must be in the same Shopify organization", create the app from the store's own admin (step 2), not from a separate partner account.

**Tip:** to see profit, add a **Cost per item** to each product in Shopify (Products → a product → Pricing). Alfred shows "No cost set" until you do.

## 3. Switch on the extras (2 minutes)

- [ ] **Settings → Modules → Allow pop-ups**, so alerts appear on your screen even when Alfred is in the background.
- [ ] **Store → Store settings:** choose when you get your **daily briefing pop-up** (8:00 am to start with), and at what stock level to warn you.

## 4. Stocks and crypto (5 minutes)

1. **Settings → Modules → Stocks and crypto:** switch it on. Alfred opens the Markets page.
2. Crypto works straight away. For stocks, sign up free at **finnhub.io/register**, copy the API key from your dashboard, paste it on the Markets page and click **Save**.
3. Add what you follow: type "AAPL", "Bitcoin" or "SOL" and click **Add**, or tell Alfred "add Nvidia to my watchlist".
4. Optional: add price alerts ("let me know if Bitcoin goes below 40,000"), and set how big a daily move should pop up (5% to start).

Try: "How's my watchlist doing?", "Tell me about Nvidia: what are analysts saying?", "Why is Solana down today?"

It's research only: Alfred won't trade, and he won't tell you what to buy or sell.

## 5. Try it

Say "Hey Alfred", then:

- "How's the store doing today?"
- "Which orders still need shipping?"
- "What's my margin on [a product]?"
- "Put [a product] up to [price]." Then: "Yes, approve it."
- "I restocked [a product], set it to 40." Then approve it in **Approvals**, or say "approve it".
- "Order 1042 shipped with YunExpress, tracking YT123." The customer gets Shopify's shipping email once you approve.

Nothing in your shop changes until you approve it, either on the **Approvals** page or by saying "yes, approve it" straight after Alfred asks.

The first "Hey Alfred" each day starts with your store briefing.

## If something's wrong

- Logs are in `%USERPROFILE%\.openjarvis\logs`. Send me `server.log` and `wake.log`.
- **"Shopify refused the key"** or **"missing some access":** in the Dev Dashboard, check the version has every scope from Alfred's list. Release it again, then click **Update** on the app's page in Shopify admin.
- **Answers feel slow or vague:** check that Claude is the model in use. In Chat, press **Ctrl+K** and pick **claude-opus-5-5**.

## Coming later (needs you at your PC)

- **WhatsApp alerts and supplier messages:** need a WhatsApp connection set up on your PC.
- **Customer email replies:** need you to sign in to Gmail from Alfred.
- **Ad spend (Meta, TikTok):** needs your ad-account access.

Then the next modules: product research, social media and blood sugar.
