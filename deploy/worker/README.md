# ALFRED cloud worker (optional)

ALFRED checks your shops, email, business system, markets and glucose while
the app is open on your PC. The cloud worker is **optional**: a small server
you rent yourself that keeps running the checks you choose while the PC is
off, and sends the alerts to your phone.

- It runs the same code as the PC app, headless. It has **no chat, no
  approvals and no AI keys**: it can't send an email, change a shop or
  approve anything. It only checks and tells you.
- **Only what you choose moves**, per workspace and per module. Glucose moves
  only after a separate yes.
- Everything the PC sends is encrypted with a key made from the pairing code,
  and saved on the server encrypted with a second key that only you hold
  (`ALFRED_WORKER_KEY`).
- When the PC comes back, it collects what the worker found. You don't see
  the same alert twice and your phone isn't pinged twice.

> **Cost.** A small server costs about **$5 to $25 a month** (any provider
> with Docker, 1 CPU and 1 GB of memory is enough). ALFRED never rents one for
> you: choosing a provider and paying is your call.

## What you need

1. A small Linux server with Docker and Docker Compose.
2. A web address (domain or subdomain) pointing at the server's IP: an
   `A` record such as `worker.example.com`.
3. Ports 80 and 443 open. Caddy uses them to get a free HTTPS certificate.

## Set it up

On the server, in a copy of this repository:

```bash
cp deploy/worker/.env.example deploy/worker/.env
```

```bash
openssl rand -base64 32 | tr '+/' '-_'
```

Put that key in `deploy/worker/.env` as `ALFRED_WORKER_KEY`, and set
`WORKER_DOMAIN`. Keep a copy of the key somewhere safe: without it, the
worker can't read what it saved, and you'd need to link it again.

```bash
docker compose -f deploy/worker/docker-compose.yml up -d --build
```

Show the pairing code. It is never written to the logs:

```bash
docker compose -f deploy/worker/docker-compose.yml exec worker python -m openjarvis.modules.worker code
```

## Link it from the PC

1. Open ALFRED → **Background** → **Cloud worker**.
2. Paste `https://` plus your `WORKER_DOMAIN`, and the pairing code.
3. Tick what the worker should check, per workspace. Health needs its own
   yes.
4. Press **Send settings**. ALFRED keeps the worker up to date after that.

Integrations then shows **Checked 24/7** next to each service the worker
covers, and the PC stops sending phone alerts for those (the worker sends
them).

## Phone alerts

Alerts go through [ntfy](https://ntfy.sh), which is free and open source. Set
it up on the PC's Background page first; the worker uses the same private
topic. By default a message says only what kind of alert it is ("Store
alert. Open ALFRED for details."). Health alerts never say more.

To run your own ntfy server too, set `NTFY_DOMAIN` in `.env`, remove the `#`s
from the ntfy block in `Caddyfile`, then:

```bash
docker compose -f deploy/worker/docker-compose.yml --profile ntfy up -d
```

## Unlink or move

- **Unlink** on the Background page tells the worker to delete everything it
  holds: settings, keys, alerts. It keeps only its pairing code, so it can be
  linked again.
- To start fresh, stop it and delete the `worker-data` volume.

## Check it's running

```bash
docker compose -f deploy/worker/docker-compose.yml ps
```

```bash
curl https://worker.example.com/healthz
```

Every other address needs the pairing and answers 401 without it.
