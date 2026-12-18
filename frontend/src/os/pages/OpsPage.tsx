import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { AlertTriangle, Boxes, CalendarClock, KeyRound, Mic, RefreshCw, Ship, Wallet } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi } from '../modules/api';
import { useModules } from '../modules/state';
import { cents, hoursText, opsApi, type OpsOverview, type OpsStatus, type Run } from '../ops/api';
import { useProfile } from '../personal/profile';
import { Empty, Page, Panel, errorText } from '../ui/page';

const INTRO =
  "ALFRED reads your business system (orders, deliveries, stock by yard, money owed and inquiries) through a small read-only API your developer adds. It can't change anything there.";

function Tile({ label, value, note, warn }: { label: string; value: string; note?: string; warn?: boolean }) {
  return (
    <div className="jos-panel p-4 min-w-0">
      <div className="jos-label">{label}</div>
      <div className="mt-2 text-[26px] font-semibold tracking-tight jos-mono truncate" style={{ color: warn ? 'var(--color-warning)' : 'var(--color-text)' }}>
        {value}
      </div>
      {note && <div className="mt-1 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{note}</div>}
    </div>
  );
}

function when(ts: number | null | undefined): string {
  if (!ts) return '';
  return new Date(ts * 1000).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
}

function RunRow({ r, late }: { r: Run; late?: boolean }) {
  const state = r.delivered ? 'Delivered' : late ? 'Not marked delivered' : r.confirmed ? 'Confirmed' : 'Not confirmed';
  const color = r.delivered ? 'var(--color-success)' : late || !r.confirmed ? 'var(--color-warning)' : 'var(--color-text-secondary)';
  return (
    <li className="flex items-center gap-3 py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
      {late && <span className="jos-mono w-24 shrink-0" style={{ color: 'var(--color-text-tertiary)' }}>{r.date}</span>}
      <span className="w-28 shrink-0 truncate" style={{ color: 'var(--color-text)' }}>{r.driver || 'Run'}</span>
      <span className="jos-mono w-10 shrink-0" style={{ color: 'var(--color-text-tertiary)' }}>{r.slot || ''}</span>
      <span className="flex-1 min-w-0 truncate jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{r.orders.map((o) => `#${o}`).join(', ')}</span>
      <span className="text-[13px] shrink-0" style={{ color }}>{state}</span>
    </li>
  );
}

function Missing({ text }: { text?: string }) {
  return text ? <Empty>Not available: {text}</Empty> : null;
}

export function OpsPage() {
  const navigate = useNavigate();
  const refreshModules = useModules((s) => s.refresh);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [status, setStatus] = useState<OpsStatus | null>(null);
  const [data, setData] = useState<OpsOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [form, setForm] = useState({ name: '', base_url: '', token: '' });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    opsApi.status().then(setStatus).catch((e) => setError(errorText(e)));
  }, []);

  const load = useCallback(async (fresh = false) => {
    setLoading(true);
    setError('');
    try {
      setData(await opsApi.overview(fresh));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (status?.connected && status.enabled) void load();
  }, [status?.connected, status?.enabled, load]);

  const changed = (s: OpsStatus) => {
    setStatus(s);
    void refreshModules();
    void reloadPrompts();
  };

  const switchOn = async () => {
    setBusy(true);
    try {
      await modulesApi.toggle('ops', true);
      changed(await opsApi.status());
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const connect = async () => {
    setBusy(true);
    try {
      const s = await opsApi.connect(form.base_url, form.token, form.name);
      setForm({ name: '', base_url: '', token: '' });
      changed(s);
      toast.success('Connected. ALFRED can read your business system now.');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const disconnect = async () => {
    if (!window.confirm('Disconnect? ALFRED forgets the key; nothing in your business system changes.')) return;
    try {
      changed(await opsApi.disconnect());
      setData(null);
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const save = async (patch: Parameters<typeof opsApi.saveSettings>[0]) => {
    try {
      setStatus(await opsApi.saveSettings(patch));
      void load();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  if (!status) {
    return (
      <Page label="Business" title="Operations">
        {error ? <p className="mt-6" style={{ color: 'var(--color-error)' }}>{error}</p> : <Empty>Loading…</Empty>}
      </Page>
    );
  }

  if (!status.available) {
    return (
      <Page label="Business" title="Operations" intro={INTRO}>
        <Panel className="mt-6">
          <p className="text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
            Operations belongs to a business workspace, so business data never mixes with your personal one. Switch to (or create) a workspace for the business first.
          </p>
          <button type="button" className="jos-btn mt-4" onClick={() => navigate('/workspaces')}>Open Workspaces</button>
        </Panel>
      </Page>
    );
  }

  if (!status.enabled) {
    return (
      <Page label="Business" title="Operations" intro={INTRO}>
        <Panel className="mt-6">
          <p className="text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>The Operations module is off in this workspace.</p>
          <button type="button" className="jos-btn jos-btn-primary mt-4" disabled={busy} onClick={() => void switchOn()}>Switch it on</button>
        </Panel>
      </Page>
    );
  }

  if (!status.connected) {
    return (
      <Page label="Business" title="Operations" intro={INTRO}>
        <div className="mt-6 grid gap-5 lg:grid-cols-[1.2fr_1fr] items-start">
          <Panel title={<span className="inline-flex items-center gap-2"><KeyRound size={17} style={{ color: 'var(--color-accent)' }} /> Connect your business system</span>}>
            <div className="grid gap-3">
              <label className="grid gap-1.5">
                <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>Business name (shown in briefings)</span>
                <input className="jos-input h-10" value={form.name} maxLength={60} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="My Container Co" />
              </label>
              <label className="grid gap-1.5">
                <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>API address (from your developer)</span>
                <input className="jos-input h-10 jos-mono" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://www.example.com/api/alfred/v1" autoComplete="off" />
              </label>
              <label className="grid gap-1.5">
                <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>Read-only key</span>
                <input className="jos-input h-10 jos-mono" type="password" value={form.token} onChange={(e) => setForm({ ...form, token: e.target.value })} placeholder="Paste the key here" autoComplete="off" />
              </label>
              <button type="button" className="jos-btn jos-btn-primary justify-self-start" disabled={busy || !form.base_url || !form.token} onClick={() => void connect()}>
                {busy ? 'Checking…' : 'Check and connect'}
              </button>
            </div>
          </Panel>
          <Panel title="How it works">
            <ol className="grid gap-2 text-[14px] list-decimal pl-5" style={{ color: 'var(--color-text-secondary)' }}>
              <li>Your developer adds the read-only ALFRED API to your business system. The exact spec is in <span className="jos-mono">jarvis/OPS_API.md</span>.</li>
              <li>They create one key and give it to you in person or by phone, not by email or chat.</li>
              <li>You paste it here. It's kept in Windows' credential vault on this PC and never shown again.</li>
              <li>ALFRED checks every 15 minutes while it's open. Your developer can switch the key off at any time.</li>
            </ol>
            <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>ALFRED never needs your website login, the database password or your hosting account.</p>
          </Panel>
        </div>
      </Page>
    );
  }

  const s = data?.summary;
  const owed = data?.owed;
  const waiting = (data?.inquiries ?? []).filter((i) => !i.answered);
  const unconfirmed = (data?.tomorrow.runs ?? []).filter((r) => !r.confirmed).length;
  const cur = data?.currency ?? '';

  return (
    <Page
      wide
      label="Business"
      title={status.name || 'Operations'}
      intro={data ? `Read from your business system at ${when(data.checked_at)}. Checked every ${status.check_every_minutes ?? 15} minutes while ALFRED is open.` : INTRO}
      actions={
        <button type="button" className="jos-btn" aria-label="Check now" title="Check now" onClick={() => void load(true)} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
        </button>
      }
    >
      {(error || status.refused) && (
        <div role="alert" className="mt-5 flex items-start gap-3 p-4 rounded-xl text-[14px]" style={{ border: '1px solid rgba(224,138,138,0.3)', background: 'rgba(224,138,138,0.07)', color: 'var(--color-text-secondary)' }}>
          <AlertTriangle size={17} className="shrink-0 mt-0.5" style={{ color: 'var(--color-error)' }} />
          <span>{error || status.error}{status.refused && ' Ask your developer for a new key, then disconnect and connect again.'}</span>
        </div>
      )}

      <div className="mt-6 grid gap-3 grid-cols-2 lg:grid-cols-5">
        <Tile label="Orders today" value={s?.orders ? String(s.orders.today) : '—'} note={s?.orders ? `${s.orders.thisWeek} this week` : undefined} />
        <Tile label="Deliveries" value={data ? String(data.today.runs.length) : '—'} note={data ? `today · ${data.tomorrow.runs.length} tomorrow${unconfirmed ? ` (${unconfirmed} not confirmed)` : ''}` : undefined} warn={unconfirmed > 0} />
        <Tile label="Money owed" value={owed ? cents(owed.total_cents, cur) : '—'} note={owed ? (owed.overdue.length ? `${owed.overdue.length} past ${status.settings?.owed_days} days` : 'Nothing overdue') : 'Key has no money access'} warn={!!owed?.overdue.length} />
        <Tile label="Inquiries waiting" value={data ? String(waiting.length) : '—'} note={waiting.length ? `oldest ${hoursText(Math.max(...waiting.map((i) => i.waiting_hours ?? 0)))}` : undefined} />
        <Tile label="Oversold" value={data ? String(data.oversold.length) : '—'} warn={!!data?.oversold.length} />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.3fr_1fr] items-start">
        <Panel title={<span className="inline-flex items-center gap-2"><CalendarClock size={17} style={{ color: 'var(--color-accent)' }} /> Deliveries</span>}>
          {!data ? <Empty>Loading…</Empty> : (
            <div className="grid gap-4">
              {([['Today', data.today], ['Tomorrow', data.tomorrow]] as const).map(([label, day]) => (
                <div key={label}>
                  <div className="jos-label mb-1">{label}{day.date ? ` · ${day.date}` : ''}</div>
                  {!day.available ? <Missing text={data.missing[label.toLowerCase()]} /> : day.runs.length === 0 ? <Empty>No runs.</Empty> : (
                    <ul>{day.runs.map((r, i) => <RunRow key={i} r={r} />)}</ul>
                  )}
                </div>
              ))}
              {data.past_due.length > 0 && (
                <div>
                  <div className="jos-label mb-1" style={{ color: 'var(--color-warning)' }}>Earlier runs not marked delivered</div>
                  <ul>{data.past_due.map((r, i) => <RunRow key={i} r={r} late />)}</ul>
                </div>
              )}
            </div>
          )}
        </Panel>

        <div className="grid gap-5">
          <Panel title={<span className="inline-flex items-center gap-2"><Wallet size={16} style={{ color: 'var(--color-accent)' }} /> Money owed</span>} aside={owed ? <span className="jos-mono text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>{cents(owed.total_cents, cur)}</span> : undefined}>
            {!data ? <Empty>Loading…</Empty> : !owed ? <Missing text={data.missing.owed} /> : owed.items.length === 0 ? <Empty>Nobody owes anything.</Empty> : (
              <ul>
                {owed.items.map((i) => {
                  const late = owed.overdue.some((x) => x.order === i.order);
                  return (
                    <li key={i.order} className="flex items-center gap-3 py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                      <span className="jos-mono w-16 shrink-0" style={{ color: 'var(--color-text)' }}>#{i.order}</span>
                      <span className="flex-1 min-w-0 truncate" style={{ color: late ? 'var(--color-warning)' : 'var(--color-text-tertiary)' }}>
                        {i.daysSinceDelivery != null ? `Delivered ${i.daysSinceDelivery} days ago` : 'Not delivered yet'}
                        {i.invoiceStatus ? ` · invoice ${i.invoiceStatus}` : ''}
                        {i.mismatch ? ' · totals differ' : ''}
                      </span>
                      <span className="jos-mono shrink-0" style={{ color: 'var(--color-text-secondary)' }}>{cents(i.owedCents, cur)}</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
          <Panel title="Inquiries waiting">
            {!data ? <Empty>Loading…</Empty> : data.missing.inquiries ? <Missing text={data.missing.inquiries} /> : waiting.length === 0 ? <Empty>All answered.</Empty> : (
              <ul>
                {waiting.map((i) => {
                  const late = (i.waiting_hours ?? 0) >= (status.settings?.inquiry_hours ?? 2);
                  return (
                    <li key={i.id} className="flex items-center gap-3 py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                      <span className="flex-1 capitalize" style={{ color: 'var(--color-text)' }}>{i.channel || 'Inquiry'}</span>
                      <span className="jos-mono" style={{ color: late ? 'var(--color-warning)' : 'var(--color-text-tertiary)' }}>{hoursText(i.waiting_hours)}</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
          {data && data.alerts.length > 0 && (
            <Panel title={<span className="inline-flex items-center gap-2"><AlertTriangle size={16} style={{ color: 'var(--color-warning)' }} /> From your system</span>}>
              <ul>
                {data.alerts.map((a) => (
                  <li key={a.id} className="py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)', color: 'var(--color-text-secondary)' }}>
                    <span style={{ color: a.severity === 'high' ? 'var(--color-warning)' : 'var(--color-text)' }}>{a.type || 'Alert'}{a.order ? ` · #${a.order}` : ''}</span>
                    {a.message && <span className="block text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{a.message}</span>}
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.3fr_1fr] items-start">
        <Panel title={<span className="inline-flex items-center gap-2"><Boxes size={17} style={{ color: 'var(--color-accent)' }} /> Stock by yard</span>}>
          {!data ? <Empty>Loading…</Empty> : data.missing.stock ? <Missing text={data.missing.stock} /> : data.stock.length === 0 ? <Empty>No stock listed.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full text-[14px]">
                <thead>
                  <tr className="text-left" style={{ color: 'var(--color-text-tertiary)' }}>
                    <th className="font-normal py-2 pr-3">Yard</th>
                    <th className="font-normal py-2 px-3">Style</th>
                    <th className="font-normal py-2 px-3 text-right">System</th>
                    <th className="font-normal py-2 px-3 text-right">Depot</th>
                    <th className="font-normal py-2 pl-3 text-right">Difference</th>
                  </tr>
                </thead>
                <tbody>
                  {data.stock.map((i, n) => (
                    <tr key={n} style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                      <td className="py-2 pr-3" style={{ color: 'var(--color-text-secondary)' }}>{i.yard}</td>
                      <td className="py-2 px-3" style={{ color: i.oversold ? 'var(--color-warning)' : 'var(--color-text)' }}>{i.style}{i.oversold && ' · oversold'}</td>
                      <td className="py-2 px-3 text-right jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{i.count}</td>
                      <td className="py-2 px-3 text-right jos-mono" style={{ color: 'var(--color-text-tertiary)' }} title={i.depotReportedAt ? `Depot report ${i.depotReportedAt}` : undefined}>{i.depotCount ?? '—'}</td>
                      <td className="py-2 pl-3 text-right jos-mono" style={{ color: i.difference ? 'var(--color-warning)' : 'var(--color-text-tertiary)' }}>{i.difference ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
        <Panel title={<span className="inline-flex items-center gap-2"><Ship size={17} style={{ color: 'var(--color-accent)' }} /> On the way</span>}>
          {!data ? <Empty>Loading…</Empty> : data.missing.pipeline ? <Missing text={data.missing.pipeline} /> : data.pipeline.length === 0 ? <Empty>Nothing on the way.</Empty> : (
            <ul>
              {data.pipeline.map((p, n) => (
                <li key={n} className="flex items-center gap-3 py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                  <span className="jos-mono w-8 text-right" style={{ color: 'var(--color-text)' }}>{p.quantity}</span>
                  <span className="flex-1 min-w-0 truncate" style={{ color: 'var(--color-text)' }}>{p.style}</span>
                  <span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{[p.stage, p.eta && `ETA ${p.eta}`].filter(Boolean).join(' · ')}</span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Panel title={<span className="inline-flex items-center gap-2"><Mic size={16} style={{ color: 'var(--color-accent)' }} /> Ask Alfred</span>}>
          <ul className="grid gap-1.5 text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
            <li>“What's going on with the business today?”</li>
            <li>“Who still owes us money?”</li>
            <li>“Which deliveries tomorrow aren't confirmed?”</li>
            <li>“How many 40-foot high cubes do we have at the north yard?”</li>
            <li>“What's on the way, and when does it land?”</li>
          </ul>
        </Panel>
        <Panel title="Alert settings">
          {status.settings && (
            <div className="grid gap-2">
              {([
                ['Money owed counts as late after (days)', 'owed_days', 1, 120, 1],
                ['Only for amounts of at least ($, 0 = any)', 'big_owed', 0, 10000000, 1],
                ['Inquiry waiting too long after (hours)', 'inquiry_hours', 0.25, 72, 0.25],
              ] as const).map(([label, key, min, max, step]) => (
                <label key={key} className="flex items-center justify-between gap-4 py-1">
                  <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>{label}</span>
                  <input
                    className="jos-input h-9 w-28 jos-mono text-right"
                    type="number"
                    min={min}
                    max={max}
                    step={step}
                    defaultValue={status.settings![key]}
                    aria-label={label}
                    onBlur={(e) => {
                      const v = Number(e.target.value);
                      if (Number.isFinite(v) && v !== status.settings![key]) void save({ [key]: v });
                    }}
                  />
                </label>
              ))}
              <label className="flex items-center justify-between gap-4 py-1">
                <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>Warn about tomorrow's unconfirmed runs from</span>
                <input className="jos-input h-9 w-32 jos-mono" type="time" defaultValue={status.settings.confirm_after} aria-label="Unconfirmed runs warning time" onBlur={(e) => e.target.value && e.target.value !== status.settings!.confirm_after && void save({ confirm_after: e.target.value })} />
              </label>
            </div>
          )}
          <div className="mt-4 flex items-center justify-between gap-4 pt-4" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
            <span className="text-[13px] min-w-0 truncate jos-mono" style={{ color: 'var(--color-text-tertiary)' }} title={status.base_url}>{status.base_url}</span>
            <button type="button" className="jos-btn shrink-0" onClick={() => void disconnect()}>Disconnect</button>
          </div>
        </Panel>
      </div>
    </Page>
  );
}
