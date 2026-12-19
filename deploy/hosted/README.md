# A shared ALFRED for family businesses

**Optional. It costs money, and nothing here runs until you start it.** A small
server is about $5 to $25 a month. ALFRED never rents a server, makes a sign-in
client or signs up for anything for you.

Your ALFRED on your PC stays exactly as it is: private, no sign-in, only
reachable from that PC. This is a **second** ALFRED on a server you control, for
the business workspaces you want to share. In it:

- everyone signs in with their Google account (or another standard OpenID
  Connect provider);
- only people you add can get in, and each sees only the workspaces they're in;
- each person has a role in each workspace;
- your Personal workspace and health data are never there: the health screens
  and routes don't exist in a shared ALFRED, even for you;
- every change, and every refused change, goes in an audit log;
- backups are encrypted.

| Role | Can |
| --- | --- |
| Owner (you) | Everything, in every shared workspace, including adding admins |
| Admin | Settings, connections, modules and people (not other admins) |
| Operator | Day-to-day work: approvals, tasks for the departments, chat |
| Viewer | Look only |
| Auditor | Look, and read the audit log |

## 1. A server and a web address

Any small Linux server with Docker. Point a web address (an A record, for
example `alfred.example.com`) at it. Open ports 80 and 443 only.

## 2. The sign-in client (Google)

In the Google Cloud console: *APIs & Services → Credentials → Create
credentials → OAuth client ID → Web application*.

- Authorised redirect URI: `https://alfred.example.com/auth/callback`
- Consent screen: *External*, the scopes `openid`, `email`, `profile` only. While
  it's in *Testing*, add each person's email as a test user.

Copy the client ID and client secret. They go only in `deploy/hosted/.env` on
the server, never in the repository.

## 3. Settings and start

```bash
cp deploy/hosted/.env.example deploy/hosted/.env
nano deploy/hosted/.env
mkdir -p deploy/hosted/backups && sudo chown 10001:10001 deploy/hosted/backups
docker compose -f deploy/hosted/docker-compose.yml run --rm alfred python -m openjarvis.modules.hosted backup-key
docker compose -f deploy/hosted/docker-compose.yml up -d --build
```

If any setting is missing, ALFRED refuses to start rather than run without
sign-in.

## 4. First sign-in

Open `https://alfred.example.com` and sign in with the owner email. You start
with one workspace, *Shared business*: rename it, or make new ones from a
template (store, containers, finance, education, research peptides) on
**Workspaces**. Add an AI key on **System → Cloud models** (it's billed to you).

## 5. Add people

**Sharing → People in …**: their sign-in email and a role. They can sign in
straight away. Removing someone from their last workspace signs them out
everywhere at once.

## Backups

```bash
docker compose -f deploy/hosted/docker-compose.yml exec alfred python -m openjarvis.modules.hosted backup /backups
```

Each backup is one encrypted file in `deploy/hosted/backups/`; the newest 14
are kept. Run it daily from the server's cron, and copy the folder somewhere
else. To restore into a fresh, empty data folder:

```bash
docker compose -f deploy/hosted/docker-compose.yml run --rm alfred python -m openjarvis.modules.hosted restore /backups/alfred-YYYYMMDD-HHMMSS.backup /data
```

## What's shared and what isn't

- Chat history stays in each person's own browser.
- The notification list shows each person only their workspaces' alerts. Read
  marks are shared by everyone in the workspace.
- Pop-up alerts, the wake word and voice are features of the PC app.
- One chat answers at a time, so the assistant always works in the asker's
  workspace; others wait a moment.
