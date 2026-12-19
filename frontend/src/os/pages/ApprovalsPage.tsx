import { useCallback, useEffect, useState } from 'react';
import { AlarmClock, Briefcase, Check, CheckCheck, Clock, Lock, Pencil, RotateCcw, ShieldAlert, ShoppingBag, X } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type Approval, type EditableField } from '../modules/api';
import { useModules } from '../modules/state';
import { Empty, Page, Panel, errorText } from '../ui/page';

const STATUS: Record<Approval['status'], { label: string; color: string }> = {
  pending: { label: 'Waiting', color: 'var(--color-accent)' },
  postponed: { label: 'Later', color: 'var(--color-text-secondary)' },
  running: { label: 'Running', color: 'var(--color-accent)' },
  done: { label: 'Done', color: 'var(--color-success)' },
  failed: { label: 'Failed', color: 'var(--color-error)' },
  rejected: { label: 'Rejected', color: 'var(--color-text-tertiary)' },
  expired: { label: 'Expired', color: 'var(--color-text-tertiary)' },
};

function when(ts: number): string {
  const d = new Date(ts * 1000);
  const today = new Date();
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === today.toDateString() ? `Today ${time}` : `${d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })} ${time}`;
}

/** Times to bring a proposal back, in Unix seconds. */
export function postponeChoices(now = new Date()): { label: string; until: number }[] {
  const tomorrow9 = new Date(now);
  tomorrow9.setDate(now.getDate() + 1);
  tomorrow9.setHours(9, 0, 0, 0);
  const nextWeek9 = new Date(now);
  nextWeek9.setDate(now.getDate() + 7);
  nextWeek9.setHours(9, 0, 0, 0);
  return [
    { label: 'In an hour', until: Math.round(now.getTime() / 1000) + 3600 },
    { label: 'Tomorrow 9am', until: Math.round(tomorrow9.getTime() / 1000) },
    { label: 'Next week', until: Math.round(nextWeek9.getTime() / 1000) },
  ];
}

function currentValue(item: Approval, f: EditableField): string {
  const v = item.params?.[f.name];
  return v === undefined || v === null ? '' : String(v);
}

function Fact({ label, children, tone }: { label: string; children: string; tone?: string }) {
  if (!children) return null;
  return (
    <div className="text-[13px] leading-snug">
      <span className="jos-label mr-1.5">{label}</span>
      <span style={{ color: tone ?? 'var(--color-text-secondary)' }}>{children}</span>
    </div>
  );
}

function EditForm({ item, onDone }: { item: Approval; onDone: () => void }) {
  const fields = item.editable ?? [];
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.name, currentValue(item, f)])));
  const [saving, setSaving] = useState(false);

  const save = async () => {
    const changes: Record<string, string | number> = {};
    for (const f of fields) {
      const v = values[f.name]?.trim() ?? '';
      if (v === currentValue(item, f)) continue;
      changes[f.name] = f.type === 'text' ? v : Number(v);
    }
    if (Object.keys(changes).length === 0) {
      onDone();
      return;
    }
    setSaving(true);
    try {
      await modulesApi.modify(item.id, changes);
      toast.success('Changed. It still waits for your yes.');
      onDone();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mt-3 flex flex-wrap items-end gap-3 p-3 rounded-xl" style={{ background: 'rgba(128,220,232,0.04)', border: '1px solid var(--color-border-subtle)' }}>
      {fields.map((f) => (
        <label key={f.name} className="grid gap-1 text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>
          {f.label}
          <input
            className="jos-input h-9 w-40"
            type={f.type === 'text' ? 'text' : 'number'}
            step={f.type === 'money' ? '0.01' : f.type === 'integer' ? '1' : 'any'}
            min={f.minimum ?? undefined}
            max={f.maximum ?? undefined}
            value={values[f.name] ?? ''}
            onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
          />
        </label>
      ))}
      <button type="button" className="jos-btn jos-btn-primary" disabled={saving} onClick={() => void save()}>
        {saving ? 'Saving…' : 'Save change'}
      </button>
      <button type="button" className="jos-btn" onClick={onDone}>Cancel</button>
    </div>
  );
}

function ApprovalCard({ item, busy, onDecide, onPostpone, reload }: {
  item: Approval;
  busy: boolean;
  onDecide: (item: Approval, approve: boolean) => void;
  onPostpone: (item: Approval, until: number, label: string) => void;
  reload: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [later, setLater] = useState(false);
  const running = item.status === 'running';
  const canEdit = (item.editable ?? []).length > 0;

  return (
    <div className="jos-panel p-5" data-approval={item.kind}>
      <div className="flex flex-wrap items-start gap-4">
        <div className="grid place-items-center w-10 h-10 rounded-xl shrink-0" style={{ background: 'rgba(128,220,232,0.1)', color: 'var(--color-accent)' }}>
          <ShoppingBag size={18} />
        </div>
        <div className="flex-1 min-w-[240px]">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[16px] font-medium" style={{ color: 'var(--color-text)' }}>{item.title}</span>
            {item.workspace_name && (
              <span className="inline-flex items-center gap-1 text-[12px] px-2 py-0.5 rounded-full" style={{ color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)' }}>
                <Briefcase size={11} /> {item.workspace_name}
              </span>
            )}
          </div>
          <div className="text-[14px] mt-0.5 whitespace-pre-line max-h-72 overflow-auto" style={{ color: item.details.includes('Warning') ? 'var(--color-warning)' : 'var(--color-text-secondary)' }}>{item.details}</div>

          <div className="mt-2.5 grid gap-1">
            <Fact label="Why">{item.reason ?? ''}</Fact>
            <Fact label="Result">{item.outcome ?? ''}</Fact>
            <Fact label="Risk" tone="var(--color-warning)">{item.risks ?? ''}</Fact>
            <Fact label="Cost">{item.cost ?? ''}</Fact>
            {item.reversible === false ? (
              <div className="flex items-center gap-1.5 text-[13px]" style={{ color: 'var(--color-warning)' }}>
                <ShieldAlert size={13} /> Can’t be undone once done.
              </div>
            ) : item.reversible ? (
              <div className="flex items-center gap-1.5 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
                <RotateCcw size={13} /> {item.undo ? `To undo: ${item.undo}` : 'Can be undone.'}
              </div>
            ) : null}
          </div>

          {(item.edits ?? []).length > 0 && (
            <ul className="mt-2 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
              {(item.edits ?? []).flatMap((e) => e.notes.map((note, n) => (
                <li key={`${e.at}-${n}`} className="flex items-center gap-1.5"><Pencil size={11} /> Changed {when(e.at)}: {note}</li>
              )))}
            </ul>
          )}

          <div className="flex items-center gap-1.5 mt-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
            <Clock size={12} /> {when(item.created_at)}
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {canEdit && (
            <button type="button" className="jos-btn" disabled={busy || running} onClick={() => setEditing((v) => !v)}>
              <Pencil size={15} /> Change
            </button>
          )}
          <div className="relative">
            <button type="button" className="jos-btn" disabled={busy || running} onClick={() => setLater((v) => !v)} aria-expanded={later}>
              <AlarmClock size={15} /> Later
            </button>
            {later && (
              <div className="absolute right-0 top-full mt-1 z-30 rounded-xl p-1.5 w-44 shadow-xl" style={{ background: '#111920', border: '1px solid var(--color-border)' }}>
                {postponeChoices().map((c) => (
                  <button
                    key={c.label}
                    type="button"
                    className="w-full text-left px-2.5 py-2 rounded-lg text-[14px] cursor-pointer hover:bg-[rgba(128,220,232,0.08)]"
                    style={{ color: 'var(--color-text)' }}
                    onClick={() => { setLater(false); onPostpone(item, c.until, c.label); }}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
            )}
          </div>
          <button type="button" className="jos-btn" disabled={busy || running} onClick={() => onDecide(item, false)}>
            <X size={16} /> Reject
          </button>
          <button type="button" className="jos-btn jos-btn-primary" disabled={busy || running} onClick={() => onDecide(item, true)}>
            <Check size={16} /> {busy || running ? 'Working…' : 'Approve'}
          </button>
        </div>
      </div>
      {editing && <EditForm item={item} onDone={() => { setEditing(false); reload(); }} />}
    </div>
  );
}

export function ApprovalsPage() {
  const setPending = useModules((s) => s.setPending);
  const [items, setItems] = useState<Approval[] | null>(null);
  const [busy, setBusy] = useState('');

  const load = useCallback(async () => {
    try {
      const r = await modulesApi.approvals();
      setItems(r.items);
      setPending(r.pending);
    } catch (e) {
      toast.error(errorText(e));
      setItems([]);
    }
  }, [setPending]);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(), 15000);
    return () => window.clearInterval(t);
  }, [load]);

  const decide = async (item: Approval, approve: boolean) => {
    setBusy(item.id);
    try {
      const r = approve ? await modulesApi.approve(item.id) : await modulesApi.reject(item.id);
      if (r.status === 'done') toast.success(r.result || 'Done');
      else if (r.status === 'failed') toast.error(`Didn’t work: ${r.result}`);
      else toast(`Rejected: ${item.title}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy('');
      void load();
    }
  };

  const postpone = async (item: Approval, until: number, label: string) => {
    setBusy(item.id);
    try {
      await modulesApi.postpone(item.id, until);
      toast(`Back in your inbox ${label.toLowerCase()}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy('');
      void load();
    }
  };

  const all = items ?? [];
  const pending = all.filter((i) => i.status === 'pending' || i.status === 'running');
  const later = all.filter((i) => i.status === 'postponed');
  const history = all.filter((i) => !['pending', 'running', 'postponed'].includes(i.status));

  return (
    <Page
      label="Inbox"
      title="Approvals"
      intro="ALFRED never changes a shop or anything else on his own. What he proposes waits here, from every workspace, until you approve it, here or by saying “yes, approve it”. You can change the details first or put it off. Unanswered ones lapse after a week."
    >
      <div className="mt-6 grid gap-3">
        {items === null ? <Empty>Loading…</Empty> : pending.length === 0 ? (
          <div className="jos-panel p-8 grid place-items-center text-center">
            <CheckCheck size={28} style={{ color: 'var(--color-success)' }} />
            <p className="mt-3 text-[15px]" style={{ color: 'var(--color-text)' }}>Nothing waiting for you.</p>
            <p className="mt-1 text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>Ask ALFRED for a change, for example “put the posture corrector up to $29.99”.</p>
          </div>
        ) : pending.map((item) => (
          <ApprovalCard key={item.id} item={item} busy={busy === item.id} onDecide={(i, a) => void decide(i, a)} onPostpone={(i, u, l) => void postpone(i, u, l)} reload={() => void load()} />
        ))}
      </div>

      {later.length > 0 && (
        <Panel className="mt-6" title="Put off for later">
          <ul>
            {later.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <AlarmClock size={14} style={{ color: 'var(--color-text-tertiary)' }} />
                <span className="flex-1 min-w-[200px]" style={{ color: 'var(--color-text)' }}>
                  {item.title}
                  {item.workspace_name && <span className="ml-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{item.workspace_name}</span>}
                </span>
                <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Back {item.postponed_until ? when(item.postponed_until) : 'later'}</span>
                <button type="button" className="jos-btn" disabled={busy === item.id} onClick={() => void decide(item, true)}>
                  <Check size={14} /> Approve now
                </button>
                <button type="button" className="jos-btn" disabled={busy === item.id} onClick={() => void decide(item, false)}>
                  <X size={14} /> Reject
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      {history.length > 0 && (
        <Panel className="mt-6" title="History">
          <ul>
            {history.map((item) => (
              <li key={item.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <span className="w-20 shrink-0 text-[13px]" style={{ color: STATUS[item.status].color }}>{STATUS[item.status].label}</span>
                <span className="flex-1 min-w-[200px]" style={{ color: 'var(--color-text)' }}>
                  {item.title}
                  {item.workspace_name && <span className="ml-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{item.workspace_name}</span>}
                  <span className="block text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{item.result || item.details}</span>
                </span>
                <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{when(item.decided_at ?? item.created_at)}</span>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <p className="mt-6 flex items-center gap-1.5 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
        <Lock size={12} /> Approvals and their history stay on this computer, in each workspace’s own folder.
      </p>
    </Page>
  );
}
