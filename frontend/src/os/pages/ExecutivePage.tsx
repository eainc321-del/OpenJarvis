import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { CalendarDays, Check, ListChecks, MessageSquare, Plus, RefreshCw, Trash2, X } from 'lucide-react';
import { toast } from 'sonner';
import { useAppStore } from '../../lib/store';
import { setPendingDraft } from '../draft';
import {
  HORIZONS,
  execApi,
  type Briefing,
  type BriefingKind,
  type BriefingSettings,
  type CalendarStatus,
  type Goal,
  type Horizon,
  type Plan,
  type Recommendation,
} from '../executive/api';
import { activeWorkspace, useModules } from '../modules/state';
import { Row } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

const WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];

function Tag({ children, tone = 'var(--color-text-tertiary)' }: { children: React.ReactNode; tone?: string }) {
  return (
    <span className="inline-flex items-center h-6 px-2 rounded-md text-[12px] whitespace-nowrap" style={{ border: '1px solid var(--color-border)', color: tone }}>
      {children}
    </span>
  );
}

function clock(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

// -- today's plan -------------------------------------------------------------

function TodayPlan({ plan, onRefresh, busy }: { plan: Plan | null; onRefresh: () => void; busy: boolean }) {
  const navigate = useNavigate();
  const last = plan?.changes[plan.changes.length - 1];
  return (
    <Panel
      title="What to do today"
      aside={
        <button type="button" className="jos-btn" onClick={onRefresh} disabled={busy} aria-label="Work the plan out again">
          <RefreshCw size={14} className={busy ? 'animate-spin' : ''} /> Check again
        </button>
      }
    >
      {plan === null ? <Empty>Working it out…</Empty> : plan.items.length === 0 ? (
        <Empty>Nothing needs you today from what ALFRED can see. Add goals below, or connect the store and calendar.</Empty>
      ) : (
        <ol className="grid gap-2" aria-label="Today's plan">
          {plan.items.map((i) => (
            <li key={i.key} className="flex items-start gap-3 p-3 rounded-xl" style={{ border: '1px solid var(--color-border-subtle)' }} data-plan-item={i.kind}>
              <span className="jos-mono w-6 h-6 shrink-0 grid place-items-center rounded-md text-[13px]" style={{ background: 'rgba(128,220,232,0.1)', color: 'var(--color-accent)' }}>{i.rank}</span>
              <div className="min-w-0 flex-1">
                <button
                  type="button"
                  className="text-left text-[15px] font-medium cursor-pointer hover:underline"
                  style={{ color: 'var(--color-text)' }}
                  onClick={() => i.link && navigate(i.link)}
                  disabled={!i.link}
                >
                  {i.title}
                </button>
                <p className="text-[14px] mt-0.5" style={{ color: 'var(--color-text-secondary)' }}>{i.why}</p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  <Tag>{i.source}</Tag>
                  <Tag tone={i.basis === 'fact' ? 'var(--color-success)' : 'var(--color-warning)'}>
                    {i.basis === 'fact' ? 'Checked fact' : 'Assumption'}
                  </Tag>
                </div>
              </div>
            </li>
          ))}
        </ol>
      )}
      {last && (last.added.length > 0 || last.removed.length > 0) && (
        <div className="mt-4 p-3 rounded-xl text-[14px]" style={{ background: 'rgba(118,188,164,0.06)', border: '1px solid rgba(118,188,164,0.2)' }} aria-label="What changed">
          <div className="jos-label mb-1.5">Changed at {clock(last.at)}</div>
          {last.added.map((a) => <p key={`a${a.title}`} style={{ color: 'var(--color-text-secondary)' }}>+ <b style={{ color: 'var(--color-text)' }}>{a.title}</b>: {a.why}</p>)}
          {last.removed.map((r) => <p key={`r${r.title}`} style={{ color: 'var(--color-text-secondary)' }}>− <b style={{ color: 'var(--color-text)' }}>{r.title}</b>: {r.why}</p>)}
        </div>
      )}
      {plan && plan.gaps.length > 0 && (
        <div className="mt-3 text-[13px]" style={{ color: 'var(--color-warning)' }}>
          {plan.gaps.map((g) => <p key={g}>{g}</p>)}
        </div>
      )}
      {plan && (
        <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
          Ranked by fixed rules (calendar soon, overdue goals, late orders, approvals…), not guessed by the AI. First made {clock(plan.made_at)}, checked {clock(plan.updated_at)}.
        </p>
      )}
    </Panel>
  );
}

// -- goals ----------------------------------------------------------------------

function Goals({ goals, reload, showWorkspace }: { goals: Goal[] | null; reload: () => void; showWorkspace: boolean }) {
  const [title, setTitle] = useState('');
  const [horizon, setHorizon] = useState<Horizon>('week');
  const [due, setDue] = useState('');
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    try {
      await execApi.addGoal({ title: title.trim(), horizon, due });
      setTitle('');
      setDue('');
      reload();
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const change = async (g: Goal, c: Parameters<typeof execApi.changeGoal>[1]) => {
    try {
      await execApi.changeGoal(g.id, c);
      reload();
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const remove = async (g: Goal) => {
    try {
      await execApi.deleteGoal(g.id);
      reload();
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const groups = HORIZONS.map((h) => ({ ...h, goals: (goals ?? []).filter((g) => g.horizon === h.id) })).filter((g) => g.goals.length);

  return (
    <Panel title="Goals and priorities">
      <form onSubmit={add} className="flex flex-wrap gap-2" aria-label="Add a goal">
        <input className="jos-input flex-1 min-w-[220px]" placeholder="A goal, e.g. Launch the new product page" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Goal" maxLength={200} />
        <select className="jos-input w-[150px]" value={horizon} onChange={(e) => setHorizon(e.target.value as Horizon)} aria-label="When">
          {HORIZONS.map((h) => <option key={h.id} value={h.id}>{h.label}</option>)}
        </select>
        <input className="jos-input w-[150px]" type="date" value={due} onChange={(e) => setDue(e.target.value)} aria-label="Due date (optional)" />
        <button type="submit" className="jos-btn jos-btn-primary" disabled={!title.trim()}><Plus size={15} /> Add</button>
      </form>
      <div className="mt-4 grid gap-4">
        {goals === null ? <Empty>Loading…</Empty> : groups.length === 0 ? (
          <Empty>No goals yet. You can also say "Alfred, add a goal to…".</Empty>
        ) : groups.map((grp) => (
          <div key={grp.id}>
            <div className="jos-label mb-1.5">{grp.label}</div>
            <ul className="grid gap-1.5">
              {grp.goals.map((g) => (
                <li key={g.id} className="flex items-center gap-2 py-1.5" data-goal={g.title}>
                  <button type="button" className="w-6 h-6 rounded-md grid place-items-center cursor-pointer shrink-0" style={{ border: '1px solid var(--color-border)' }} aria-label={`Mark ${g.title} done`} onClick={() => void change(g, { status: 'done' })}>
                    <Check size={14} style={{ color: 'var(--color-text-tertiary)' }} />
                  </button>
                  {editing === g.id ? (
                    <form className="flex-1 flex gap-2" onSubmit={(e) => { e.preventDefault(); setEditing(null); if (draft.trim() && draft !== g.title) void change(g, { title: draft.trim() }); }}>
                      <input className="jos-input flex-1" value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus aria-label="Goal title" />
                      <button type="submit" className="jos-btn">Save</button>
                    </form>
                  ) : (
                    <button type="button" className="flex-1 min-w-0 text-left text-[15px] truncate cursor-text" style={{ color: 'var(--color-text)' }} onClick={() => { setEditing(g.id); setDraft(g.title); }} title="Click to edit">
                      {g.title}
                    </button>
                  )}
                  {g.overdue && <Tag tone="var(--color-error)">Overdue</Tag>}
                  {g.due && !g.overdue && <Tag>Due {g.due}</Tag>}
                  {showWorkspace && g.workspace_name && <Tag>{g.workspace_name}</Tag>}
                  <select className="jos-input h-8 w-[130px] text-[13px]" value={g.horizon} onChange={(e) => void change(g, { horizon: e.target.value as Horizon })} aria-label={`When for ${g.title}`}>
                    {HORIZONS.map((h) => <option key={h.id} value={h.id}>{h.label}</option>)}
                  </select>
                  <button type="button" className="p-1.5 cursor-pointer" aria-label={`Drop ${g.title}`} title="Drop (keeps it in history)" onClick={() => void change(g, { status: 'dropped' })}>
                    <X size={15} style={{ color: 'var(--color-text-tertiary)' }} />
                  </button>
                  <button type="button" className="p-1.5 cursor-pointer" aria-label={`Delete ${g.title}`} title="Delete for good" onClick={() => void remove(g)}>
                    <Trash2 size={15} style={{ color: 'var(--color-text-tertiary)' }} />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Panel>
  );
}

// -- briefings --------------------------------------------------------------------

function Briefings({ personal }: { personal: boolean }) {
  const navigate = useNavigate();
  const createConversation = useAppStore((s) => s.createConversation);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const [list, setList] = useState<Briefing[] | null>(null);
  const [open, setOpen] = useState<Briefing | null>(null);
  const [settings, setSettings] = useState<BriefingSettings | null>(null);

  useEffect(() => {
    execApi.briefings().then((r) => { setList(r.briefings); setOpen(r.briefings[0] ?? null); }).catch(() => setList([]));
    execApi.settings().then(setSettings).catch(() => undefined);
  }, []);

  const make = async (kind: BriefingKind) => {
    try {
      const b = await execApi.makeBriefing(kind);
      setOpen(b);
      setList((l) => [b, ...(l ?? []).filter((x) => !(x.day === b.day && x.kind === b.kind))]);
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const save = async (c: Partial<BriefingSettings>) => {
    try {
      setSettings(await execApi.saveSettings(c));
      toast.success('Saved');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const hear = (kind: BriefingKind) => {
    createConversation(selectedModel);
    setPendingDraft(`Give me my ${kind === 'weekly' ? 'weekly review' : `${kind} briefing`}.`);
    navigate('/chat?talk=1');
  };

  if (!personal) {
    return (
      <Panel title="Briefings">
        <Empty>Briefings cover every workspace, so they live in your Personal workspace.</Empty>
      </Panel>
    );
  }

  return (
    <Panel title="Briefings" aside={
      <div className="flex gap-1.5">
        {(['morning', 'evening', 'weekly'] as BriefingKind[]).map((k) => (
          <button key={k} type="button" className="jos-btn capitalize" onClick={() => void make(k)}>{k === 'weekly' ? 'Weekly review' : k}</button>
        ))}
      </div>
    }>
      {open ? (
        <div aria-label="Briefing">
          <div className="flex items-baseline justify-between gap-3">
            <h3 className="text-[15px] font-semibold" style={{ color: 'var(--color-text)' }}>{open.title} · {open.day}</h3>
            <button type="button" className="text-[13px] cursor-pointer hover:underline flex items-center gap-1" style={{ color: 'var(--color-accent)' }} onClick={() => hear(open.kind)}>
              <MessageSquare size={13} /> Hear it from Alfred
            </button>
          </div>
          <dl className="mt-2 grid gap-2">
            {open.sections.map((s) => (
              <div key={s.title} className="grid sm:grid-cols-[180px_1fr] gap-1 sm:gap-4 py-2" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <dt className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>{s.title}<div className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{s.source}</div></dt>
                <dd className="text-[14px]" style={{ color: 'var(--color-text)' }}>{s.text}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : list === null ? <Empty>Loading…</Empty> : <Empty>No briefings yet. They arrive at the times below, or make one now.</Empty>}
      {list && list.length > 1 && (
        <div className="mt-3 flex flex-wrap gap-1.5" aria-label="Earlier briefings">
          {list.slice(0, 10).map((b) => (
            <button key={`${b.day}-${b.kind}`} type="button" className="h-7 px-2.5 rounded-md text-[12px] cursor-pointer" style={{ border: '1px solid var(--color-border)', color: open === b ? 'var(--color-text)' : 'var(--color-text-tertiary)' }} onClick={() => setOpen(b)}>
              {b.day.slice(5)} {b.kind}
            </button>
          ))}
        </div>
      )}
      {settings && (
        <div className="mt-4">
          <Row label="Morning briefing" hint="Pops up once a day at or after this time. Empty: off.">
            <input className="jos-input w-[140px]" type="time" defaultValue={settings.morning} onBlur={(e) => e.target.value !== settings.morning && void save({ morning: e.target.value })} aria-label="Morning briefing time" />
          </Row>
          <Row label="Evening briefing" hint="What got done, what's left, tomorrow. Empty: off.">
            <input className="jos-input w-[140px]" type="time" defaultValue={settings.evening} onBlur={(e) => e.target.value !== settings.evening && void save({ evening: e.target.value })} aria-label="Evening briefing time" />
          </Row>
          <Row label="Weekly review" hint="On this day, at the evening time.">
            <select className="jos-input w-[160px] capitalize" value={settings.weekly_day} onChange={(e) => void save({ weekly_day: e.target.value })} aria-label="Weekly review day">
              {WEEKDAYS.map((d) => <option key={d} value={d} className="capitalize">{d}</option>)}
            </select>
          </Row>
        </div>
      )}
    </Panel>
  );
}

// -- recommendations -----------------------------------------------------------------

function Recommendations() {
  const [items, setItems] = useState<Recommendation[] | null>(null);
  const load = useCallback(() => {
    execApi.recommendations().then((r) => setItems(r.recommendations)).catch(() => setItems([]));
  }, []);
  useEffect(load, [load]);

  const decide = async (r: Recommendation, status: Recommendation['status']) => {
    try {
      await execApi.decide(r.id, status);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const list = (label: string, xs: string[]) => xs.length > 0 && (
    <div><span style={{ color: 'var(--color-text-tertiary)' }}>{label}: </span>{xs.join('; ')}</div>
  );

  return (
    <Panel title="Recommendations">
      {items === null ? <Empty>Loading…</Empty> : items.length === 0 ? (
        <Empty>When Alfred recommends something important, it's saved here in full: evidence, risks, cost, confidence and alternatives. Ask "what would you recommend for…?".</Empty>
      ) : (
        <div className="grid gap-3">
          {items.map((r) => (
            <article key={r.id} className="p-4 rounded-xl text-[14px] grid gap-1.5" style={{ border: '1px solid var(--color-border-subtle)', color: 'var(--color-text-secondary)' }} data-recommendation={r.id}>
              <div className="flex items-start justify-between gap-3">
                <h3 className="text-[15px] font-semibold" style={{ color: 'var(--color-text)' }}>{r.action}</h3>
                <div className="flex gap-1.5 shrink-0">
                  <Tag tone={r.urgency === 'high' ? 'var(--color-warning)' : undefined}>Urgency {r.urgency}</Tag>
                  <Tag>Confidence {r.confidence}</Tag>
                </div>
              </div>
              <p>{r.reasoning}</p>
              <div><span style={{ color: 'var(--color-success)' }}>Facts: </span>{r.evidence.join('; ')}</div>
              {r.assumptions.length > 0 && <div><span style={{ color: 'var(--color-warning)' }}>Assumptions: </span>{r.assumptions.join('; ')}</div>}
              <div className="grid sm:grid-cols-2 gap-x-6 gap-y-1">
                {r.benefit && <div><span style={{ color: 'var(--color-text-tertiary)' }}>Benefit: </span>{r.benefit}</div>}
                {r.risks && <div><span style={{ color: 'var(--color-text-tertiary)' }}>Risks: </span>{r.risks}</div>}
                {r.cost && <div><span style={{ color: 'var(--color-text-tertiary)' }}>Cost: </span>{r.cost}</div>}
                {r.time && <div><span style={{ color: 'var(--color-text-tertiary)' }}>Time: </span>{r.time}</div>}
              </div>
              {list('Alternatives', r.alternatives)}
              <div><span style={{ color: 'var(--color-text-tertiary)' }}>Needs approval: </span>{r.approvals || 'nothing'}</div>
              {list('Next steps', r.next_steps)}
              <div className="mt-2 flex gap-2">
                <button type="button" className="jos-btn jos-btn-primary" onClick={() => void decide(r, 'taken')}><Check size={14} /> I'll do it</button>
                <button type="button" className="jos-btn" onClick={() => void decide(r, 'dismissed')}>Dismiss</button>
              </div>
            </article>
          ))}
        </div>
      )}
      <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>Marking one taken doesn't do anything by itself: actions still go through Approvals.</p>
    </Panel>
  );
}

// -- calendar -----------------------------------------------------------------------

function Calendar({ personal }: { personal: boolean }) {
  const [status, setStatus] = useState<CalendarStatus | null>(null);
  const [id, setId] = useState('');
  const [secret, setSecret] = useState('');
  const load = useCallback(() => { execApi.calendar().then(setStatus).catch(() => undefined); }, []);
  useEffect(load, [load]);

  const connect = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const { url } = await execApi.connectCalendar(id.trim(), secret.trim());
      setSecret('');
      window.open(url, '_blank', 'noopener');
      toast.message('Finish in the Google tab, then come back.');
      window.setTimeout(load, 15000);
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const disconnect = async () => {
    try {
      await execApi.disconnectCalendar();
      load();
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  if (!personal) return null;
  return (
    <Panel title={<span className="flex items-center gap-2"><CalendarDays size={16} /> Google Calendar</span>} aside={status?.connected ? <button type="button" className="jos-btn" onClick={() => void disconnect()}>Disconnect</button> : undefined}>
      {status === null ? <Empty>Loading…</Empty> : status.connected ? (
        <>
          {status.error && <p className="text-[14px]" style={{ color: 'var(--color-warning)' }}>{status.error}</p>}
          {status.events.length === 0 ? <Empty>Nothing on your calendar today.</Empty> : (
            <ul className="grid gap-1.5" aria-label="Today's events">
              {status.events.map((e) => (
                <li key={`${e.start}${e.title}`} className="text-[14px] flex gap-3">
                  <span className="jos-mono w-[70px] shrink-0" style={{ color: 'var(--color-accent)' }}>{e.all_day ? 'All day' : clock(e.start)}</span>
                  <span style={{ color: 'var(--color-text)' }}>{e.title}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>Read-only: ALFRED can see events but can't add, change or delete them.</p>
        </>
      ) : (
        <form onSubmit={connect} className="grid gap-2" aria-label="Connect Google Calendar">
          <p className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
            Read-only access so today's plan and briefings include your schedule. You need your own free Google OAuth client
            (type "Desktop app"); the home setup guide walks through it. Its ID and secret stay in this computer's credential store.
          </p>
          <input className="jos-input" placeholder="Client ID (…apps.googleusercontent.com)" value={id} onChange={(e) => setId(e.target.value)} aria-label="Google client ID" autoComplete="off" />
          <input className="jos-input" type="password" placeholder={status.has_client ? 'Client secret (saved; leave empty to reuse)' : 'Client secret'} value={secret} onChange={(e) => setSecret(e.target.value)} aria-label="Google client secret" autoComplete="off" />
          <div><button type="submit" className="jos-btn jos-btn-primary" disabled={!status.has_client && (!id.trim() || !secret.trim())}>Connect (read-only)</button></div>
          <p className="text-[12px] jos-mono" style={{ color: 'var(--color-text-tertiary)' }}>Asks only for: {status.scope}</p>
        </form>
      )}
    </Panel>
  );
}

// -- the page -----------------------------------------------------------------------

export function ExecutivePage() {
  const ws = useModules(activeWorkspace);
  const personal = ws ? ws.private : true;
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [goals, setGoals] = useState<Goal[] | null>(null);

  const loadPlan = useCallback(async () => {
    setBusy(true);
    try {
      setPlan(await execApi.plan());
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }, []);

  const loadGoals = useCallback(() => {
    execApi.goals().then((r) => setGoals(r.goals)).catch(() => setGoals([]));
  }, []);

  useEffect(() => {
    void loadPlan();
    loadGoals();
  }, [loadPlan, loadGoals]);

  const reload = () => {
    loadGoals();
    void loadPlan();
  };

  return (
    <Page
      wide
      label="Executive"
      title={<span className="flex items-center gap-2.5"><ListChecks size={24} style={{ color: 'var(--color-accent)' }} /> Today and goals</span>}
      intro={personal
        ? 'Your day across every workspace: a ranked plan with reasons and sources, your goals, briefings and recommendations.'
        : `Plan, goals and recommendations for ${ws?.name ?? 'this business'} only. Your personal goals and calendar stay in Personal.`}
    >
      <div className="mt-6 grid gap-5 2xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <div className="grid gap-5 content-start">
          <TodayPlan plan={plan} onRefresh={() => void loadPlan()} busy={busy} />
          <Recommendations />
        </div>
        <div className="grid gap-5 content-start">
          <Goals goals={goals} reload={reload} showWorkspace={personal} />
          <Calendar personal={personal} />
          <Briefings personal={personal} />
        </div>
      </div>
    </Page>
  );
}
