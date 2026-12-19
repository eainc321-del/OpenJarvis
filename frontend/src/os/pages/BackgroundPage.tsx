// jarvis-os: Background — the checks ALFRED runs on its own, phone
// notifications through ntfy, and the optional cloud worker (Phase G).
import { useCallback, useEffect, useState } from 'react';
import { Cloud, Copy, Play, RefreshCw, Smartphone, Unlink } from 'lucide-react';
import { toast } from 'sonner';
import {
  backgroundApi,
  type Background,
  type BackgroundJob,
  type PushSettings,
  type WorkerStatus,
} from '../modules/api';
import { useModules } from '../modules/state';
import { Row, Segmented, Toggle } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

const soft = { color: 'var(--color-text-secondary)' };
const faint = { color: 'var(--color-text-tertiary)' };

const EVERY = [1, 5, 10, 15, 30, 60, 120, 360, 1440];

export function everyLabel(m: number): string {
  if (m < 60) return `${m} min`;
  if (m < 1440) return `${m / 60} h`;
  return 'day';
}

export function ago(ts?: number | null): string {
  if (!ts) return 'never';
  const s = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function JobRow({ job, onChange, onRun, busy }: {
  job: BackgroundJob;
  onChange: (body: Partial<{ enabled: boolean; every: number; cap: number }>) => void;
  onRun: () => void;
  busy: boolean;
}) {
  const last = job.last ?? {};
  const options = EVERY.includes(job.every) ? EVERY : [...EVERY, job.every].sort((a, b) => a - b);
  return (
    <div className="py-4 grid gap-3 sm:grid-cols-[1fr_auto] sm:items-center" data-job={job.id} style={{ borderTop: '1px solid var(--color-border-subtle)', opacity: job.relevant ? 1 : 0.6 }}>
      <div className="min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-[15px]" style={{ color: 'var(--color-text)' }}>{job.label}</span>
          {!job.relevant && <span className="text-[12px]" style={faint}>Nothing to check here yet</span>}
          {job.capped && <span className="text-[12px]" style={{ color: 'var(--color-warning)' }}>Daily limit reached</span>}
        </div>
        <p className="text-[13px] mt-0.5" style={soft}>{job.what}</p>
        <p className="text-[12px] mt-1" style={faint}>
          {last.at ? (
            <>
              Last ran {ago(last.at)}
              {last.ok === false ? (
                <span style={{ color: 'var(--color-error)' }}> · didn’t work: {last.error}</span>
              ) : (
                <> · found {last.found ?? 0}</>
              )}
              {` · ${job.runs_today} of ${job.cap} runs today`}
            </>
          ) : 'Hasn’t run yet'}
        </p>
      </div>
      <div className="flex items-center gap-2 flex-wrap">
        <label className="text-[13px] flex items-center gap-1.5" style={soft}>
          Every
          <select
            className="jos-input !w-auto !h-8 !py-0"
            aria-label={`How often: ${job.label}`}
            value={job.every}
            disabled={!job.enabled}
            onChange={(e) => onChange({ every: Number(e.target.value) })}
          >
            {options.map((m) => <option key={m} value={m}>{everyLabel(m)}</option>)}
          </select>
        </label>
        <label className="text-[13px] flex items-center gap-1.5" style={soft} title="The most runs a day, so a check can't use up a service's free allowance">
          Max a day
          <input
            className="jos-input !w-20 !h-8"
            type="number"
            min={1}
            max={2000}
            aria-label={`Daily limit: ${job.label}`}
            defaultValue={job.cap}
            key={`${job.id}-${job.cap}`}
            disabled={!job.enabled}
            onBlur={(e) => {
              const v = Number(e.target.value);
              if (v && v !== job.cap) onChange({ cap: v });
            }}
          />
        </label>
        <button type="button" className="jos-btn !h-8" disabled={busy || !job.enabled} onClick={onRun} title="Run this check now">
          <Play size={13} /> Run now
        </button>
        <Toggle checked={job.enabled} onChange={(v) => onChange({ enabled: v })} label={`${job.label} on`} />
      </div>
    </div>
  );
}

function PushPanel({ push, onChange }: { push: PushSettings; onChange: (p: PushSettings) => void }) {
  const [server, setServer] = useState(push.server);
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => setServer(push.server), [push.server]);

  const save = async (body: Parameters<typeof backgroundApi.push>[0], done?: string) => {
    setBusy(true);
    try {
      onChange(await backgroundApi.push(body));
      if (done) toast.success(done);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const test = async () => {
    setBusy(true);
    try {
      onChange(await backgroundApi.testPush());
      toast.success('Sent. It should reach your phone in a few seconds.');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel className="mt-5" title={<span className="flex items-center gap-2"><Smartphone size={16} /> Phone notifications</span>}>
      <p className="text-[14px]" style={soft}>
        Alerts reach your phone through ntfy, a free, open-source notification app. Install ntfy on your phone, then
        subscribe to the private topic below. Nothing is sent until you switch this on.
      </p>
      <Row label="Send alerts to my phone" hint="Uses the same priorities and quiet hours as Notifications.">
        <Toggle checked={push.enabled} disabled={busy} onChange={(v) => void save({ enabled: v }, v ? 'Phone notifications on.' : 'Phone notifications off.')} label="Send alerts to my phone" />
      </Row>
      {push.topic && (
        <Row label="Your private topic" hint="Anyone who knows it can read your alerts. Treat it like a password.">
          <div className="flex items-center gap-2 min-w-0">
            <code className="text-[13px] truncate px-2 py-1 rounded-lg min-w-0" style={{ background: 'var(--color-input-bg)', color: 'var(--color-text)' }} data-testid="push-topic">
              {push.subscribe_url}
            </code>
            <button
              type="button"
              className="jos-btn !h-8 shrink-0"
              onClick={() => void navigator.clipboard?.writeText(push.subscribe_url).then(() => toast.success('Copied.'))}
              title="Copy the address to paste into the ntfy app"
            >
              <Copy size={13} /> Copy
            </button>
          </div>
          <button type="button" className="mt-2 text-[13px] underline cursor-pointer" style={faint} disabled={busy} onClick={() => void save({ new_topic: true }, 'New topic made. Subscribe to it again on your phone.')}>
            Make a new topic
          </button>
        </Row>
      )}
      <Row label="What a message says" hint="Health alerts always stay short, whatever you choose.">
        <Segmented
          value={push.detail}
          disabled={busy}
          options={[{ id: 'short', label: 'Only the kind of alert' }, { id: 'full', label: 'Full detail' }]}
          onChange={(v) => void save({ detail: v })}
        />
        <p className="text-[12px] mt-2" style={faint}>
          {push.detail === 'short'
            ? 'For example: “Store alert. Open ALFRED for details.”'
            : 'For example: “Demo shop: Order #1001 not shipped in 3 days”. The text passes through the ntfy server.'}
        </p>
      </Row>
      <Row label="When" hint="While you're using ALFRED on this PC, alerts show here instead.">
        <Segmented
          value={push.when}
          disabled={busy}
          options={[{ id: 'away', label: 'Only when I’m away' }, { id: 'always', label: 'Always' }]}
          onChange={(v) => void save({ when: v })}
        />
      </Row>
      <Row label="ntfy server" hint="ntfy.sh is free. Or use your own server (https).">
        <div className="flex gap-2">
          <input className="jos-input" aria-label="ntfy server" value={server} onChange={(e) => setServer(e.target.value)} />
          <button type="button" className="jos-btn shrink-0" disabled={busy || server === push.server} onClick={() => void save({ server }, 'Saved.')}>Save</button>
        </div>
      </Row>
      <Row label="Access token" hint="Only for your own server with sign-in. Kept with your keys.">
        <div className="flex gap-2">
          <input className="jos-input" type="password" autoComplete="off" aria-label="ntfy access token" placeholder={push.has_token ? 'Saved (hidden)' : 'Optional'} value={token} onChange={(e) => setToken(e.target.value)} />
          <button type="button" className="jos-btn shrink-0" disabled={busy || !token} onClick={() => void save({ token }, 'Token saved.').then(() => setToken(''))}>Save</button>
        </div>
      </Row>
      <div className="flex items-center gap-3 pt-4" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
        <button type="button" className="jos-btn jos-btn-primary" disabled={busy || !push.enabled} onClick={() => void test()}>Send a test</button>
        <span className="text-[13px]" style={faint}>{push.last_sent ? `Last sent ${new Date(push.last_sent).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}` : 'Nothing sent yet'}</span>
      </div>
    </Panel>
  );
}

function WorkerLinkForm({ onLinked }: { onLinked: (w: WorkerStatus) => void }) {
  const [url, setUrl] = useState('https://');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const link = async () => {
    setBusy(true);
    try {
      onLinked(await backgroundApi.link(url.trim(), code.trim()));
      setCode('');
      toast.success('Linked. Choose what the worker should check.');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="mt-3 text-[13px] px-4 py-3 rounded-xl" style={{ border: '1px solid var(--color-border)', ...soft }}>
        <strong style={{ color: 'var(--color-text)' }}>Optional, and it costs money.</strong> A small server of your own costs about $5 to $25 a
        month. ALFRED never rents one for you. The setup steps are in <code>deploy/worker/README.md</code>.
      </div>
      <Row label="Worker address" hint="The https address you gave the worker.">
        <input className="jos-input" aria-label="Worker address" value={url} onChange={(e) => setUrl(e.target.value)} />
      </Row>
      <Row label="Pairing code" hint="Shown by the worker's code command. Never written to its logs.">
        <input className="jos-input" type="password" autoComplete="off" aria-label="Pairing code" value={code} onChange={(e) => setCode(e.target.value)} />
      </Row>
      <button type="button" className="jos-btn jos-btn-primary mt-2" disabled={busy || code.trim().length < 20 || !/^https?:\/\/.+/.test(url.trim())} onClick={() => void link()}>
        Link worker
      </button>
    </>
  );
}

function WorkerChoices({ worker, onChange }: { worker: WorkerStatus; onChange: (w: WorkerStatus) => void }) {
  const [chosen, setChosen] = useState<Record<string, string[]>>(worker.chosen);
  const [healthOk, setHealthOk] = useState(worker.health_ok);
  const [busy, setBusy] = useState('');
  useEffect(() => {
    setChosen(worker.chosen);
    setHealthOk(worker.health_ok);
  }, [worker.chosen, worker.health_ok]);

  const wantsHealth = Object.values(chosen).some((m) => m.includes('health'));
  const dirty = JSON.stringify(chosen) !== JSON.stringify(worker.chosen) || healthOk !== worker.health_ok;

  const flip = (ws: string, mod: string, on: boolean) =>
    setChosen((c) => {
      const now = new Set(c[ws] ?? []);
      if (on) now.add(mod);
      else now.delete(mod);
      return { ...c, [ws]: [...now].sort() };
    });

  const act = async (what: string, fn: () => Promise<WorkerStatus | { added: number }>, done: (r: never) => string) => {
    setBusy(what);
    try {
      const r = await fn();
      if ('configured' in r) onChange(r);
      toast.success(done(r as never));
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy('');
    }
  };

  return (
    <>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        {worker.eligible.map((ws) => (
          <div key={ws.id} className="rounded-xl p-4" style={{ border: '1px solid var(--color-border)' }} data-worker-ws={ws.id}>
            <div className="text-[14px] font-medium" style={{ color: 'var(--color-text)' }}>{ws.name}</div>
            <div className="mt-2 grid gap-1.5">
              {ws.modules.map((m) => (
                <label key={m.id} className="flex items-center gap-2 text-[14px] cursor-pointer" style={m.on ? soft : faint}>
                  <input
                    type="checkbox"
                    checked={(chosen[ws.id] ?? []).includes(m.id)}
                    disabled={!m.on && !(chosen[ws.id] ?? []).includes(m.id)}
                    onChange={(e) => flip(ws.id, m.id, e.target.checked)}
                  />
                  {m.name}
                  {!m.on && <span className="text-[12px]">(off here)</span>}
                  {m.needs_yes && <span className="text-[12px]" style={{ color: 'var(--color-warning)' }}>needs your yes</span>}
                </label>
              ))}
            </div>
          </div>
        ))}
      </div>
      {wantsHealth && (
        <label className="mt-3 flex items-start gap-2 text-[13px] px-4 py-3 rounded-xl cursor-pointer" style={{ border: '1px solid var(--color-warning)', ...soft }}>
          <input type="checkbox" className="mt-0.5" checked={healthOk} onChange={(e) => setHealthOk(e.target.checked)} />
          <span>
            Yes, keep my glucose readings and my LibreLinkUp or Nightscout login on my worker, encrypted, so it can warn me while
            this PC is off. Phone messages about health never say more than “Health alert”.
          </span>
        </label>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button type="button" className="jos-btn jos-btn-primary" disabled={!!busy || !dirty} onClick={() => void act('choose', () => backgroundApi.choose(chosen, healthOk), () => 'Saved. Send the settings to the worker next.')}>
          Save choices
        </button>
        <button type="button" className="jos-btn" disabled={!!busy || dirty} onClick={() => void act('sync', backgroundApi.sync, () => 'Sent to the worker.')}>
          <RefreshCw size={13} className={busy === 'sync' ? 'animate-spin' : ''} /> Send settings{worker.pending_sync ? ' (changed)' : ''}
        </button>
        <button type="button" className="jos-btn" disabled={!!busy} onClick={() => void act('pull', backgroundApi.pull, (r: { added: number }) => (r.added ? `Brought in ${r.added} alert${r.added === 1 ? '' : 's'}.` : 'Nothing new from the worker.'))}>
          Bring in its alerts
        </button>
        <button
          type="button"
          className="jos-btn ml-auto"
          disabled={!!busy}
          onClick={() => {
            if (!window.confirm('Unlink the worker? It will delete the settings, keys and alerts it holds.')) return;
            void act('unlink', backgroundApi.unlink, () => 'Unlinked. The worker deleted what it held.');
          }}
        >
          <Unlink size={13} /> Unlink
        </button>
      </div>
    </>
  );
}

function WorkerPanel({ worker, onChange }: { worker: WorkerStatus; onChange: (w: WorkerStatus) => void }) {
  const live = worker.configured && worker.reachable;
  const moved = Object.values(worker.chosen).reduce((n, m) => n + m.length, 0);
  return (
    <Panel className="mt-5" title={<span className="flex items-center gap-2"><Cloud size={16} /> Cloud worker</span>}>
      <p className="text-[14px]" style={soft}>
        A small server of your own that runs the checks you choose while this PC is off, and sends the alerts to your phone. It
        can’t chat, send email, change a shop or approve anything. Only what you tick below moves to it, encrypted.
      </p>
      {!worker.configured ? (
        <WorkerLinkForm onLinked={onChange} />
      ) : (
        <>
          <div className="mt-3 flex items-center gap-2 text-[14px] flex-wrap" data-worker-state={live ? 'live' : 'quiet'}>
            <span className="jos-dot" style={{ background: live ? 'var(--color-success)' : 'var(--color-warning)' }} />
            <span style={{ color: 'var(--color-text)' }}>{live ? 'Reachable' : 'Not heard from recently'}</span>
            <span style={faint}>· {worker.url}</span>
          </div>
          <p className="text-[13px] mt-1" style={faint}>
            Last contact {ago(worker.last_contact)} · settings sent {ago(worker.last_sync)} ·{' '}
            {moved ? `${moved} module${moved === 1 ? '' : 's'} checked 24/7` : 'nothing chosen yet'}
            {!live && ' · this PC checks everything itself until the worker answers again'}
          </p>
          {worker.error && <p className="text-[13px] mt-1" style={{ color: 'var(--color-error)' }}>{worker.error}</p>}
          <WorkerChoices worker={worker} onChange={onChange} />
        </>
      )}
    </Panel>
  );
}

export function BackgroundPage() {
  const generation = useModules((s) => s.generation);
  const [bg, setBg] = useState<Background | null>(null);
  const [busy, setBusy] = useState('');

  const load = useCallback(async () => {
    try {
      setBg(await backgroundApi.get());
    } catch (e) {
      toast.error(errorText(e));
    }
  }, []);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(), 30000);
    return () => window.clearInterval(t);
  }, [load, generation]);

  const setJob = (job: BackgroundJob) => setBg((b) => (b ? { ...b, jobs: b.jobs.map((j) => (j.id === job.id ? job : j)) } : b));

  const changeJob = async (id: string, body: Partial<{ enabled: boolean; every: number; cap: number }>) => {
    try {
      setJob(await backgroundApi.job(id, body));
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const runJob = async (job: BackgroundJob) => {
    setBusy(job.id);
    try {
      const r = await backgroundApi.runJob(job.id);
      setJob(r);
      if (r.last.ok === false) toast.error(`${r.label}: ${r.last.error}`);
      else toast.success(`${r.label}: found ${r.last.found ?? 0}.`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy('');
    }
  };

  return (
    <Page
      label="Settings"
      title="Background"
      intro="What ALFRED checks on its own, how often, and where the alerts go. Each check has a daily limit so it can't use up a service's free allowance."
    >
      {bg === null ? <Empty>Loading…</Empty> : (
        <>
          <div className="mt-5 text-[13px] px-4 py-3 rounded-xl" style={{ border: '1px solid var(--color-border)', ...soft }} data-testid="monitor-state">
            {bg.running
              ? `Checking in the background while ALFRED runs on this PC.${bg.worker.configured && bg.worker.reachable ? ' Your cloud worker covers what you chose while it’s off.' : ' Nothing is checked while it’s closed.'}`
              : 'Background checks are off on this PC (they start with the ALFRED server). The pages still check when you open them.'}
          </div>
          <Panel className="mt-5" title="Checks">
            {bg.jobs.filter((j) => j.id !== 'worker' || bg.worker.configured).map((j) => (
              <JobRow key={j.id} job={j} busy={busy === j.id} onChange={(body) => void changeJob(j.id, body)} onRun={() => void runJob(j)} />
            ))}
          </Panel>
          <PushPanel push={bg.push} onChange={(push) => setBg((b) => (b ? { ...b, push } : b))} />
          <WorkerPanel worker={bg.worker} onChange={(worker) => setBg((b) => (b ? { ...b, worker } : b))} />
        </>
      )}
    </Page>
  );
}
