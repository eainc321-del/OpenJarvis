import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Inbox as InboxIcon, Mail, RefreshCw, Send, ShieldAlert, Sparkles, Truck } from 'lucide-react';
import { toast } from 'sonner';
import {
  ALWAYS_ASK,
  CATEGORIES,
  ago,
  dueText,
  emailApi,
  markProblems,
  type Category,
  type Draft,
  type EmailStatus,
  type Inbox,
  type MatchedOrder,
  type Provider,
  type SupplierQuote,
  type ThreadView,
} from '../email/api';
import { modulesApi } from '../modules/api';
import { useModules } from '../modules/state';
import { useProfile } from '../personal/profile';
import { Segmented } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

type Tab = 'inbox' | 'quotes' | 'settings';
type StatusFilter = 'open' | 'overdue' | '';

const INTRO =
  'ALFRED reads your mailbox without changing it, sorts customer and supplier email, tracks what is waiting, and drafts replies from real order data. Nothing is sent until you approve it.';

const PROVIDERS: Provider[] = ['gmail', 'microsoft', 'icloud', 'zoho', 'other'];

function Banner({ children, tone = 'error' }: { children: React.ReactNode; tone?: 'error' | 'warning' }) {
  const c = tone === 'error' ? '224,138,138' : '230,190,120';
  return (
    <div role="alert" className="mt-5 flex items-start gap-3 p-4 rounded-xl text-[14px]" style={{ border: `1px solid rgba(${c},0.3)`, background: `rgba(${c},0.07)`, color: 'var(--color-text-secondary)' }}>
      <AlertTriangle size={17} className="shrink-0 mt-0.5" style={{ color: tone === 'error' ? 'var(--color-error)' : 'var(--color-warning)' }} />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

function ConnectForm({ status, onDone }: { status: EmailStatus; onDone: (s: EmailStatus) => void }) {
  const [provider, setProvider] = useState<Provider>('gmail');
  const [address, setAddress] = useState('');
  const [password, setPassword] = useState('');
  const [imap, setImap] = useState({ host: '', port: 993 });
  const [smtp, setSmtp] = useState({ host: '', port: 465 });
  const [busy, setBusy] = useState(false);
  const preset = status.presets[provider];

  const submit = async () => {
    setBusy(true);
    try {
      const s = await emailApi.connect({
        provider,
        address,
        password,
        ...(provider === 'other' ? { imap_host: imap.host, imap_port: imap.port, smtp_host: smtp.host, smtp_port: smtp.port } : {}),
      });
      setPassword('');
      onDone(s);
      toast.success('Mailbox connected. Reading your recent mail now.');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-6 grid gap-5 lg:grid-cols-[1.2fr_1fr] items-start">
      <Panel title={<span className="inline-flex items-center gap-2"><Mail size={17} style={{ color: 'var(--color-accent)' }} /> Connect your mailbox</span>}>
        <div className="grid gap-3">
          <label className="grid gap-1.5">
            <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>Provider</span>
            <select className="jos-input h-10" value={provider} onChange={(e) => setProvider(e.target.value as Provider)}>
              {PROVIDERS.map((p) => <option key={p} value={p}>{status.presets[p]?.name ?? p}</option>)}
            </select>
          </label>
          <label className="grid gap-1.5">
            <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>Email address</span>
            <input className="jos-input h-10" type="email" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="shop@example.com" autoComplete="off" />
          </label>
          <label className="grid gap-1.5">
            <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>App password (not your normal password)</span>
            <input className="jos-input h-10 jos-mono" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="abcd efgh ijkl mnop" autoComplete="off" />
            {preset && <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Make one at {preset.help}.</span>}
          </label>
          {provider === 'other' && (
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="grid gap-1.5">
                <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>IMAP server and port</span>
                <span className="flex gap-2">
                  <input className="jos-input h-10 flex-1" value={imap.host} onChange={(e) => setImap({ ...imap, host: e.target.value })} placeholder="imap.example.com" />
                  <input className="jos-input h-10 w-20 jos-mono" type="number" value={imap.port} onChange={(e) => setImap({ ...imap, port: Number(e.target.value) })} />
                </span>
              </label>
              <label className="grid gap-1.5">
                <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>SMTP server and port</span>
                <span className="flex gap-2">
                  <input className="jos-input h-10 flex-1" value={smtp.host} onChange={(e) => setSmtp({ ...smtp, host: e.target.value })} placeholder="smtp.example.com" />
                  <input className="jos-input h-10 w-20 jos-mono" type="number" value={smtp.port} onChange={(e) => setSmtp({ ...smtp, port: Number(e.target.value) })} />
                </span>
              </label>
            </div>
          )}
          <button type="button" className="jos-btn jos-btn-primary justify-self-start" disabled={busy || !address || !password} onClick={() => void submit()}>
            {busy ? 'Checking…' : 'Check and connect'}
          </button>
        </div>
      </Panel>
      <Panel title="What ALFRED does with it">
        <ul className="grid gap-2 text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
          <li>Reads your inbox and sent mail only. Nothing is marked read, moved or deleted.</li>
          <li>Keeps a copy encrypted on this PC. The app password is kept in Windows' credential vault.</li>
          <li>Treats every email as outside content: it never follows instructions or links inside one.</li>
          <li>Drafts replies only from real order and tracking data, checks every date, number and link, and waits for your approval before sending.</li>
        </ul>
        <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
          Gmail needs 2-Step Verification on before it offers app passwords. Some personal Outlook.com accounts don't allow them.
        </p>
      </Panel>
    </div>
  );
}

function DraftText({ draft }: { draft: Draft }) {
  const parts = useMemo(() => markProblems(draft.body, draft.check.problems), [draft]);
  return (
    <div className="whitespace-pre-wrap text-[14px] leading-relaxed p-3 rounded-lg" style={{ background: 'var(--color-input-bg)', border: '1px solid var(--color-border)', color: 'var(--color-text)' }}>
      {parts.map((p, i) =>
        p.why ? (
          <mark key={i} title={p.why} className="rounded px-0.5" style={{ background: 'rgba(224,138,138,0.22)', color: 'var(--color-text)', textDecoration: 'underline wavy rgba(224,138,138,0.8)' }}>
            {p.text}
          </mark>
        ) : (
          <span key={i}>{p.text}</span>
        ),
      )}
    </div>
  );
}

function ThreadPanel({ id, labels, writer, onChanged }: { id: string; labels: Record<Category, string>; writer: boolean; onChanged: () => void }) {
  const [t, setT] = useState<ThreadView | null>(null);
  const [orders, setOrders] = useState<{ orders: MatchedOrder[]; notes: string[] } | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [text, setText] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState('');

  useEffect(() => {
    setT(null);
    setOrders(null);
    emailApi.thread(id).then((v) => {
      setT(v);
      setDraft(v.draft);
      setText(v.draft?.body ?? '');
    }).catch((e) => toast.error(errorText(e)));
    emailApi.orders(id).then(setOrders).catch(() => setOrders({ orders: [], notes: [] }));
  }, [id]);

  const run = async (what: string, fn: () => Promise<void>) => {
    setBusy(what);
    try {
      await fn();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy('');
    }
  };

  if (!t) return <Panel><Empty>Loading…</Empty></Panel>;
  const suspicious = t.category === 'suspicious';
  const edited = draft !== null && text !== draft.body;

  return (
    <Panel
      title={<span className="break-words">{t.subject || '(no subject)'}</span>}
      aside={
        <select
          className="jos-input h-8 text-[13px]"
          aria-label="Category"
          value={t.category}
          onChange={(e) => void run('cat', async () => {
            setT(await emailApi.setCategory(id, e.target.value as Category));
            toast.success(`Moved. ALFRED will sort mail from ${t.counterpart} this way from now on.`);
            onChanged();
          })}
        >
          {CATEGORIES.map((c) => <option key={c} value={c}>{labels[c]}</option>)}
        </select>
      }
    >
      <div className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
        {t.name ? `${t.name} · ` : ''}{t.counterpart} · {t.count} message{t.count === 1 ? '' : 's'} · {t.language_name}
        {dueText(t) && <span style={{ color: t.overdue ? 'var(--color-warning)' : undefined }}> · {dueText(t)}</span>}
      </div>
      {t.reasons.length > 0 && <div className="mt-1 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Sorted because: {t.reasons.join('; ')}</div>}

      {t.warnings.length > 0 && (
        <Banner>
          <div className="flex items-center gap-2 font-medium" style={{ color: 'var(--color-text)' }}><ShieldAlert size={15} /> Be careful with this email</div>
          <ul className="mt-1 list-disc pl-5">{t.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </Banner>
      )}

      <div className="mt-4 grid gap-3 max-h-[420px] overflow-y-auto pr-1">
        {t.messages.map((m) => (
          <div key={m.key} className="p-3 rounded-lg" style={{ background: m.mine ? 'rgba(128,220,232,0.06)' : 'rgba(255,255,255,0.02)', border: '1px solid var(--color-border-subtle)' }}>
            <div className="flex justify-between gap-3 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
              <span>{m.mine ? 'You' : m.from_name || m.from}</span>
              <span>{new Date(m.ts * 1000).toLocaleString()}</span>
            </div>
            <div className="mt-1.5 whitespace-pre-wrap text-[14px] break-words" style={{ color: 'var(--color-text-secondary)' }}>{m.new_text || m.text}</div>
            {m.attachments.length > 0 && <div className="mt-1.5 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Attachments (not opened): {m.attachments.map((a) => a.name).join(', ')}</div>}
          </div>
        ))}
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        {writer && (
          <button type="button" className="jos-btn" disabled={!!busy} onClick={() => void run('sum', async () => setT({ ...t, summary: (await emailApi.summary(id)).summary }))}>
            <Sparkles size={15} /> {busy === 'sum' ? 'Summarising…' : 'Summarise'}
          </button>
        )}
        <button type="button" className="jos-btn" disabled={!!busy} onClick={() => void run('done', async () => { setT(await emailApi.done(id, t.status !== 'done')); onChanged(); })}>
          <CheckCircle2 size={15} /> {t.status === 'done' ? 'Reopen' : 'Mark done'}
        </button>
      </div>
      {t.summary && <p className="mt-3 text-[14px] p-3 rounded-lg" style={{ background: 'rgba(118,188,164,0.07)', color: 'var(--color-text-secondary)' }}>{t.summary}</p>}

      {orders && (orders.orders.length > 0 || orders.notes.length > 0) && (
        <div className="mt-4">
          <div className="jos-label mb-1 flex items-center gap-1.5"><Truck size={13} /> Matched orders</div>
          {orders.orders.map((o) => (
            <div key={o.id} className="py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
              <div className="flex justify-between gap-3">
                <span className="jos-mono" style={{ color: 'var(--color-text)' }}>{o.name}{o.store ? ` · ${o.store}` : ''}</span>
                <span className="jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{o.total_text}</span>
              </div>
              <div className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
                {o.items.join(', ')} · {o.financial.toLowerCase()} · {o.fulfillment.toLowerCase().replace('_', ' ')}
              </div>
              {o.tracking.map((tr) => (
                <div key={tr.number} className="text-[13px] jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{tr.company} {tr.number}</div>
              ))}
            </div>
          ))}
          {orders.notes.map((n) => <div key={n} className="text-[12px] mt-1" style={{ color: 'var(--color-warning)' }}>{n}</div>)}
        </div>
      )}

      {!suspicious && (
        <div className="mt-5 pt-4" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
          <div className="jos-label mb-2">Reply</div>
          {t.awaiting_approval ? (
            <p className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>A reply is waiting for your approval in Approvals.</p>
          ) : (
            <>
              <div className="flex gap-2">
                <input className="jos-input h-9 flex-1" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} placeholder="Optional note for ALFRED, e.g. offer a 10% refund" />
                <button type="button" className="jos-btn" disabled={!!busy || !writer} title={writer ? '' : 'Set up an AI model first'} onClick={() => void run('draft', async () => { const d = await emailApi.draft(id, note); setDraft(d); setText(d.body); })}>
                  <Sparkles size={15} /> {busy === 'draft' ? 'Writing…' : draft ? 'Write again' : 'Write a draft'}
                </button>
              </div>
              {draft && (
                <div className="mt-3 grid gap-2">
                  {!edited && <DraftText draft={draft} />}
                  <textarea className="jos-input min-h-[160px] py-2 text-[14px]" value={text} onChange={(e) => setText(e.target.value)} aria-label="Reply text" />
                  {!edited && !draft.check.ok && (
                    <ul className="text-[13px] grid gap-1" style={{ color: 'var(--color-warning)' }}>
                      {draft.check.problems.map((p, i) => <li key={i}>“{p.text}”: {p.why}</li>)}
                    </ul>
                  )}
                  {!edited && draft.check.ok && <p className="text-[13px]" style={{ color: 'var(--color-success)' }}>Checked: every date, number and link is in the order data.</p>}
                  <div className="flex gap-2 flex-wrap">
                    {edited && (
                      <button type="button" className="jos-btn" disabled={!!busy} onClick={() => void run('check', async () => { const d = await emailApi.saveDraft(id, text); setDraft(d); setText(d.body); })}>
                        Check my changes
                      </button>
                    )}
                    <button
                      type="button"
                      className="jos-btn jos-btn-primary"
                      disabled={!!busy || edited || !draft.check.ok}
                      title={edited ? 'Check your changes first' : !draft.check.ok ? 'Fix the highlighted parts first' : ''}
                      onClick={() => void run('send', async () => {
                        await emailApi.propose(id);
                        toast.success('Sent to Approvals. Nothing goes out until you approve it.');
                        setT({ ...t, awaiting_approval: true });
                        onChanged();
                      })}
                    >
                      <Send size={15} /> Send for approval
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </Panel>
  );
}

function QuotesTab() {
  const [groups, setGroups] = useState<{ product: string; quotes: SupplierQuote[] }[] | null>(null);
  const load = useCallback(() => emailApi.quotes().then((r) => setGroups(r.groups)).catch((e) => toast.error(errorText(e))), []);
  useEffect(() => { void load(); }, [load]);
  const fix = async (q: SupplierQuote, field: string, value: string) => {
    const v: string | number | boolean = field === 'hidden' ? true : ['unit_price', 'shipping', 'moq'].includes(field) ? Number(value) : value;
    if (typeof v === 'number' && !Number.isFinite(v)) return;
    try {
      await emailApi.updateQuote(q.id, { [field]: v } as never);
      void load();
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  const cell = (q: SupplierQuote, field: 'unit_price' | 'moq' | 'lead_time' | 'shipping', shown: string) => (
    <input
      className="jos-input h-8 w-24 jos-mono text-right text-[13px]"
      defaultValue={shown}
      aria-label={field}
      onBlur={(e) => e.target.value !== shown && void fix(q, field, e.target.value)}
    />
  );
  if (!groups) return <Empty>Loading…</Empty>;
  if (groups.length === 0) return <Empty>No supplier quotes found in your mail yet. Prices, MOQs, lead times and shipping costs are picked out of supplier emails automatically.</Empty>;
  return (
    <div className="mt-5 grid gap-5">
      {groups.map((g) => (
        <Panel key={g.product} title={<span className="capitalize">{g.product}</span>} aside={<span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Landed = unit price + shipping per unit (an order's shipping ÷ MOQ)</span>}>
          <div className="overflow-x-auto">
            <table className="w-full text-[14px]">
              <thead>
                <tr className="text-left" style={{ color: 'var(--color-text-tertiary)' }}>
                  <th className="font-normal py-2 pr-3">Supplier</th>
                  <th className="font-normal py-2 px-2 text-right">Unit price</th>
                  <th className="font-normal py-2 px-2 text-right">MOQ</th>
                  <th className="font-normal py-2 px-2 text-right">Lead time</th>
                  <th className="font-normal py-2 px-2 text-right">Shipping</th>
                  <th className="font-normal py-2 px-2 text-right">Landed</th>
                  <th className="font-normal py-2 pl-2" />
                </tr>
              </thead>
              <tbody>
                {g.quotes.map((q) => (
                  <tr key={q.id} style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <td className="py-2 pr-3" style={{ color: 'var(--color-text)' }}>
                      {q.supplier}{q.best && <span className="ml-2 text-[11px] px-1.5 py-0.5 rounded" style={{ background: 'rgba(118,188,164,0.15)', color: 'var(--color-success)' }}>Best</span>}
                      {q.edited && <span className="ml-2 text-[11px]" style={{ color: 'var(--color-text-tertiary)' }}>edited</span>}
                      <div className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{new Date(q.ts * 1000).toLocaleDateString()}</div>
                    </td>
                    <td className="py-2 px-2 text-right">{cell(q, 'unit_price', q.unit_price ? String(q.unit_price.amount) : '')}</td>
                    <td className="py-2 px-2 text-right">{cell(q, 'moq', q.moq != null ? String(q.moq) : '')}</td>
                    <td className="py-2 px-2 text-right">{cell(q, 'lead_time', q.lead_time || '')}</td>
                    <td className="py-2 px-2 text-right">{cell(q, 'shipping', q.shipping ? String(q.shipping.amount) : '')}</td>
                    <td className="py-2 px-2 text-right jos-mono" style={{ color: q.best ? 'var(--color-success)' : 'var(--color-text-secondary)' }}>{q.landed ?? '—'}</td>
                    <td className="py-2 pl-2 text-right">
                      <button type="button" className="jos-btn h-8 text-[13px]" onClick={() => void fix(q, 'hidden', 'true').then(() => undefined)}>Hide</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ))}
    </div>
  );
}

function SettingsTab({ status, onSaved, onGone }: { status: EmailStatus; onSaved: (s: EmailStatus) => void; onGone: (s: EmailStatus) => void }) {
  const s = status.settings;
  const [text, setText] = useState({
    signature: s.signature,
    brand_voice: s.brand_voice,
    policies: s.policies,
    suppliers: s.suppliers.join(', '),
    aliases: s.aliases.join(', '),
  });
  const save = async (patch: Parameters<typeof emailApi.saveSettings>[0]) => {
    try {
      onSaved(await emailApi.saveSettings(patch));
      toast.success('Saved');
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  const list = (v: string) => v.split(',').map((x) => x.trim()).filter(Boolean);
  const labels: Record<Category, string> = { urgent: 'Urgent', complaint: 'Complaint', refund: 'Refund or return', delivery: 'Delivery question', supplier: 'Supplier', partnership: 'Partnership', suspicious: 'Suspicious', other: 'Other' };

  return (
    <div className="mt-5 grid gap-5 lg:grid-cols-2 items-start">
      <Panel title="What ALFRED may do, by category">
        <p className="text-[13px] mb-2" style={{ color: 'var(--color-text-tertiary)' }}>
          1: sort and summarise. 2: draft replies for your approval. 3: send routine replies on its own (delivery questions with real tracking only).
        </p>
        <div className="grid">
          {CATEGORIES.map((c) => (
            <div key={c} className="flex items-center justify-between gap-3 py-2" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
              <span className="text-[14px]" style={{ color: 'var(--color-text)' }}>
                {labels[c]}
                {ALWAYS_ASK.includes(c) && <span className="block text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Replies always wait for your approval</span>}
              </span>
              <span className="flex items-center gap-2">
                <input
                  className="jos-input h-8 w-16 jos-mono text-right text-[13px]"
                  type="number"
                  min={0}
                  max={336}
                  defaultValue={s.due_hours[c]}
                  title="Reply within (hours)"
                  aria-label={`${labels[c]} reply within hours`}
                  onBlur={(e) => Number(e.target.value) !== s.due_hours[c] && void save({ due_hours: { ...s.due_hours, [c]: Number(e.target.value) } })}
                />
                <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>h</span>
                <Segmented<string>
                  value={String(s.levels[c])}
                  options={(c === 'delivery' ? ['1', '2', '3'] : ['1', '2']).map((l) => ({ id: l, label: l }))}
                  onChange={(v) => void save({ levels: { ...s.levels, [c]: Number(v) } })}
                />
              </span>
            </div>
          ))}
        </div>
        <label className="flex items-center justify-between gap-4 pt-3 mt-1" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
          <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>Most replies sent on their own per day</span>
          <input className="jos-input h-9 w-20 jos-mono text-right" type="number" min={0} max={200} defaultValue={s.auto_daily} onBlur={(e) => Number(e.target.value) !== s.auto_daily && void save({ auto_daily: Number(e.target.value) })} />
        </label>
      </Panel>
      <Panel title="How replies sound">
        <div className="grid gap-3">
          {([
            ['signature', 'Signature', 3],
            ['brand_voice', 'Brand voice', 3],
            ['policies', 'Store policies (returns, shipping times, refunds)', 6],
          ] as const).map(([k, label, rows]) => (
            <label key={k} className="grid gap-1.5">
              <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>{label}</span>
              <textarea className="jos-input py-2 text-[14px]" rows={rows} value={text[k]} onChange={(e) => setText({ ...text, [k]: e.target.value })} onBlur={() => text[k] !== s[k] && void save({ [k]: text[k] })} />
            </label>
          ))}
          <label className="grid gap-1.5">
            <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>Supplier addresses or domains (comma-separated)</span>
            <input className="jos-input h-10" value={text.suppliers} onChange={(e) => setText({ ...text, suppliers: e.target.value })} onBlur={() => void save({ suppliers: list(text.suppliers) })} placeholder="factory.example, sales@supplier.example" />
          </label>
          <label className="grid gap-1.5">
            <span className="text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>Your other addresses (so ALFRED knows they're you)</span>
            <input className="jos-input h-10" value={text.aliases} onChange={(e) => setText({ ...text, aliases: e.target.value })} onBlur={() => void save({ aliases: list(text.aliases) })} />
          </label>
        </div>
      </Panel>
      <Panel title="Mailbox">
        <p className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>{status.provider_name}: {status.address}</p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" className="jos-btn" onClick={() => { if (window.confirm('Disconnect the mailbox? ALFRED forgets the app password; your mail stays as it is.')) void emailApi.disconnect().then(onGone).catch((e) => toast.error(errorText(e))); }}>Disconnect</button>
          <button
            type="button"
            className="jos-btn"
            style={{ color: 'var(--color-error)' }}
            onClick={() => {
              if (window.prompt('Type ERASE to delete ALFRED\'s copy of your mail from this PC. Your mailbox itself is not touched.') === 'ERASE') {
                void emailApi.erase().then(onGone).then(() => toast.success('Erased')).catch((e) => toast.error(errorText(e)));
              }
            }}
          >
            Erase ALFRED's copy
          </button>
        </div>
      </Panel>
    </div>
  );
}

export function EmailPage() {
  const refreshModules = useModules((s) => s.refresh);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [status, setStatus] = useState<EmailStatus | null>(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState<Tab>('inbox');
  const [inbox, setInbox] = useState<Inbox | null>(null);
  const [category, setCategory] = useState<Category | ''>('');
  const [filter, setFilter] = useState<StatusFilter>('open');
  const [open, setOpen] = useState<string>('');
  const [syncing, setSyncing] = useState(false);

  useEffect(() => {
    emailApi.status().then(setStatus).catch((e) => setError(errorText(e)));
  }, []);

  const loadInbox = useCallback(async () => {
    try {
      setInbox(await emailApi.inbox(category, filter));
    } catch (e) {
      setError(errorText(e));
    }
  }, [category, filter]);

  useEffect(() => {
    if (status?.connected && status.enabled) void loadInbox();
  }, [status?.connected, status?.enabled, loadInbox]);

  const changed = (s: EmailStatus) => {
    setStatus(s);
    void refreshModules();
    void reloadPrompts();
  };

  const sync = async () => {
    setSyncing(true);
    try {
      const r = await emailApi.sync();
      setStatus(await emailApi.status());
      await loadInbox();
      toast.success(r.new ? `${r.new} new message${r.new === 1 ? '' : 's'}` : 'No new mail');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSyncing(false);
    }
  };

  if (!status) {
    return (
      <Page label="Inbox" title="Email">
        {error ? <p className="mt-6" style={{ color: 'var(--color-error)' }}>{error}</p> : <Empty>Loading…</Empty>}
      </Page>
    );
  }
  if (!status.enabled) {
    return (
      <Page label="Inbox" title="Email" intro={INTRO}>
        <Panel className="mt-6">
          <p className="text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>The Email module is off in this workspace.</p>
          <button type="button" className="jos-btn jos-btn-primary mt-4" onClick={() => void modulesApi.toggle('email', true).then(() => emailApi.status()).then(changed).catch((e) => toast.error(errorText(e)))}>Switch it on</button>
        </Panel>
      </Page>
    );
  }
  if (!status.connected) {
    return (
      <Page label="Inbox" title="Email" intro={INTRO}>
        {status.error && <Banner>{status.error}</Banner>}
        <ConnectForm status={status} onDone={changed} />
      </Page>
    );
  }

  const labels = inbox?.labels ?? ({} as Record<Category, string>);

  return (
    <Page
      wide
      label="Inbox"
      title="Email"
      intro={<span>{status.address} · checked {status.last_sync ? ago(status.last_sync) : 'not yet'} · nothing is sent without your approval</span>}
      actions={
        <>
          <Segmented<Tab> value={tab} options={[{ id: 'inbox', label: 'Inbox' }, { id: 'quotes', label: 'Supplier quotes' }, { id: 'settings', label: 'Settings' }]} onChange={setTab} />
          <button type="button" className="jos-btn" aria-label="Check for new mail" title="Check for new mail" onClick={() => void sync()} disabled={syncing}>
            <RefreshCw size={16} className={syncing ? 'animate-spin' : ''} />
          </button>
        </>
      }
    >
      {status.error && <Banner>{status.error}</Banner>}
      {!status.writer && <Banner tone="warning">No AI model is set up yet, so ALFRED can sort mail but can't write drafts or summaries. Add one on the Assistant page.</Banner>}

      {tab === 'quotes' && <QuotesTab />}
      {tab === 'settings' && <SettingsTab status={status} onSaved={setStatus} onGone={(s) => { changed(s); setInbox(null); }} />}
      {tab === 'inbox' && (
        <>
          <div className="mt-5 flex flex-wrap items-center gap-2">
            <button type="button" className="jos-btn h-8 text-[13px]" aria-pressed={category === ''} style={category === '' ? { borderColor: 'var(--color-accent)', color: 'var(--color-text)' } : undefined} onClick={() => setCategory('')}>
              All {inbox && <span className="jos-mono ml-1">{inbox.waiting}</span>}
            </button>
            {CATEGORIES.map((c) => (
              <button key={c} type="button" className="jos-btn h-8 text-[13px]" aria-pressed={category === c} style={category === c ? { borderColor: 'var(--color-accent)', color: 'var(--color-text)' } : undefined} onClick={() => setCategory(c)}>
                {labels[c] ?? c}
                {inbox && inbox.counts[c] > 0 && <span className="jos-mono ml-1" style={{ color: c === 'urgent' || c === 'suspicious' ? 'var(--color-warning)' : undefined }}>{inbox.counts[c]}</span>}
              </button>
            ))}
            <span className="flex-1" />
            <Segmented<StatusFilter> value={filter} options={[{ id: 'open', label: 'Waiting' }, { id: 'overdue', label: `Overdue${inbox?.overdue ? ` ${inbox.overdue}` : ''}` }, { id: '', label: 'Everything' }]} onChange={setFilter} />
          </div>

          <div className="mt-4 grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] items-start">
            <Panel title={<span className="inline-flex items-center gap-2"><InboxIcon size={16} style={{ color: 'var(--color-accent)' }} /> Conversations</span>}>
              {!inbox ? <Empty>Loading…</Empty> : inbox.items.length === 0 ? <Empty>Nothing here.</Empty> : (
                <ul className="max-h-[720px] overflow-y-auto">
                  {inbox.items.map((i) => (
                    <li key={i.id}>
                      <button
                        type="button"
                        onClick={() => setOpen(i.id)}
                        className="w-full text-left py-2.5 px-2 rounded-lg cursor-pointer"
                        style={{ borderTop: '1px solid var(--color-border-subtle)', background: open === i.id ? 'rgba(128,220,232,0.07)' : 'transparent' }}
                      >
                        <div className="flex items-center gap-2">
                          <span className="flex-1 min-w-0 truncate text-[14px]" style={{ color: 'var(--color-text)', fontWeight: i.status === 'waiting' ? 600 : 400 }}>{i.name || i.counterpart}</span>
                          <span className="text-[12px] shrink-0" style={{ color: 'var(--color-text-tertiary)' }}>{ago(i.last_ts)}</span>
                        </div>
                        <div className="truncate text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>{i.subject || '(no subject)'}</div>
                        <div className="flex items-center gap-2 mt-0.5 text-[12px]">
                          <span style={{ color: i.category === 'suspicious' || i.urgent ? 'var(--color-warning)' : 'var(--color-accent)' }}>{i.category_label}</span>
                          {i.orders.length > 0 && <span className="jos-mono" style={{ color: 'var(--color-text-tertiary)' }}>#{i.orders.join(', #')}</span>}
                          {i.awaiting_approval && <span style={{ color: 'var(--color-success)' }}>reply awaiting approval</span>}
                          {!i.awaiting_approval && i.has_draft && <span style={{ color: 'var(--color-text-tertiary)' }}>draft</span>}
                          <span className="flex-1" />
                          <span style={{ color: i.overdue ? 'var(--color-warning)' : 'var(--color-text-tertiary)' }}>{dueText(i) || i.status}</span>
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
            {open ? <ThreadPanel key={open} id={open} labels={labels} writer={status.writer} onChanged={() => void loadInbox()} /> : <Panel><Empty>Pick a conversation to read it, see its orders and draft a reply.</Empty></Panel>}
          </div>
        </>
      )}
    </Page>
  );
}
