// jarvis-os: Workforce — ALFRED and the department agents of this workspace
// (Phase H): role, tools, permissions, budget, performance and history.
// Rename them, give them a colour and a note, and hand one a task.
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { CircleSlash, Hand, Pencil, Send, ShieldCheck, Wrench } from 'lucide-react';
import { toast } from 'sonner';
import { workforceApi, type Agent, type AgentEntry, type AgentReport, type Workforce } from '../modules/api';
import { useModules } from '../modules/state';
import { Row, Toggle } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';
import { ago } from './BackgroundPage';

const soft = { color: 'var(--color-text-secondary)' };
const faint = { color: 'var(--color-text-tertiary)' };

/** The named colours an agent can wear (the server checks the name). */
export const COLOR: Record<string, string> = {
  ice: '#80DCE8',
  emerald: '#76BCA4',
  amber: '#E3B76B',
  violet: '#A99BE8',
  rose: '#E59AA8',
  slate: '#9AABB8',
};

export function stateLabel(state: Agent['state']): { text: string; tone: string } {
  if (state === 'working') return { text: 'Working', tone: 'var(--color-success, #76BCA4)' };
  if (state === 'needs_setup') return { text: 'Needs connecting', tone: 'var(--color-warning, #E3B76B)' };
  return { text: 'Off', tone: 'var(--color-text-tertiary)' };
}

export function money(usd: number): string {
  if (usd === 0) return '$0';
  if (usd < 0.01) return '<$0.01';
  return `$${usd.toFixed(2)}`;
}

/** One line of an agent's history, in plain words. */
export function entryText(e: AgentEntry): string {
  if (e.kind === 'task') {
    const how = e.ok ? 'Did a task' : 'Couldn’t finish a task';
    return `${how}: “${(e.task ?? '').slice(0, 90)}”${e.cost ? ` · ${money(e.cost)}` : ''}`;
  }
  const by = e.via === 'delegated' ? ' (on a task)' : '';
  return `${e.ok ? 'Used' : 'Tried'} ${e.tool ?? 'a tool'}${by}${e.ok ? '' : ` · ${e.error ?? 'failed'}`}`;
}

function Badge({ agent }: { agent: Agent }) {
  const s = stateLabel(agent.state);
  return (
    <span className="text-[12px] px-2 py-0.5 rounded-full" style={{ border: `1px solid ${s.tone}`, color: s.tone }} data-testid={`state-${agent.id}`}>
      {s.text}
    </span>
  );
}

function Initial({ agent, size = 36 }: { agent: Agent; size?: number }) {
  const c = COLOR[agent.color] ?? COLOR.ice;
  return (
    <span
      className="grid place-items-center rounded-full shrink-0 font-semibold"
      style={{ width: size, height: size, background: `${c}22`, border: `1px solid ${c}`, color: c, fontSize: size * 0.42 }}
      aria-hidden
    >
      {agent.name.slice(0, 1).toUpperCase()}
    </span>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-[18px] font-semibold tabular-nums" style={{ color: 'var(--color-text)' }}>{value}</div>
      <div className="text-[12px]" style={faint}>{label}</div>
    </div>
  );
}

function Perms({ agent }: { agent: Agent }) {
  const cols: [string, string[], typeof Hand][] = [
    ['On its own', agent.permissions.alone, ShieldCheck],
    ['Asks you first', agent.permissions.asks, Hand],
    ['Never', agent.permissions.never, CircleSlash],
  ];
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      {cols.map(([title, items, Icon]) => (
        <div key={title}>
          <div className="text-[13px] font-medium flex items-center gap-1.5" style={{ color: 'var(--color-text)' }}>
            <Icon size={14} /> {title}
          </div>
          <ul className="mt-1.5 grid gap-1 text-[13px]" style={soft}>
            {items.length ? items.map((p) => <li key={p}>{p}</li>) : <li style={faint}>Nothing</li>}
          </ul>
        </div>
      ))}
    </div>
  );
}

function EditForm({ agent, colors, onSaved }: { agent: Agent; colors: string[]; onSaved: () => void }) {
  const [name, setName] = useState(agent.name);
  const [note, setNote] = useState(agent.note);
  const [budget, setBudget] = useState(String(agent.monthly_usd || ''));
  const [busy, setBusy] = useState(false);

  const save = async (body: Parameters<typeof workforceApi.update>[1], done = 'Saved.') => {
    setBusy(true);
    try {
      await workforceApi.update(agent.id, body);
      toast.success(done);
      onSaved();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-2">
      <Row label="Name" hint={`Leave empty to go back to “${agent.default_name}”.`}>
        <div className="flex gap-2">
          <input className="jos-input" maxLength={40} aria-label="Agent name" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="button" className="jos-btn shrink-0" disabled={busy || name === agent.name} onClick={() => void save({ name })}>Save</button>
        </div>
      </Row>
      <Row label="Colour">
        <div className="flex gap-2" role="radiogroup" aria-label="Colour">
          {colors.map((c) => (
            <button
              key={c}
              type="button"
              role="radio"
              aria-checked={agent.color === c}
              aria-label={c}
              disabled={busy}
              className="w-7 h-7 rounded-full cursor-pointer"
              style={{ background: COLOR[c] ?? c, outline: agent.color === c ? '2px solid var(--color-text)' : 'none', outlineOffset: 2 }}
              onClick={() => void save({ color: c })}
            />
          ))}
        </div>
      </Row>
      <Row label="Note for this agent" hint="How you want it to work: tone, priorities, what to watch. It reads this every time.">
        <textarea className="jos-input min-h-[80px]" maxLength={600} aria-label="Note for this agent" value={note} onChange={(e) => setNote(e.target.value)} />
        <button type="button" className="jos-btn mt-2" disabled={busy || note === agent.note} onClick={() => void save({ note })}>Save note</button>
      </Row>
      <Row label="Monthly AI budget" hint="The most its AI work may cost a month, in US dollars. Empty or 0: no limit of its own (the overall budget on AI costs still applies).">
        <div className="flex gap-2">
          <input className="jos-input !w-32" type="number" min={0} max={1000} step={0.5} aria-label="Monthly AI budget" value={budget} onChange={(e) => setBudget(e.target.value)} />
          <button type="button" className="jos-btn shrink-0" disabled={busy || Number(budget || 0) === agent.monthly_usd} onClick={() => void save({ monthly_usd: Number(budget || 0) })}>Save</button>
        </div>
      </Row>
      {agent.id !== 'alfred' && (
        <Row label="ALFRED may hand it work" hint="Off: it only works when you use its tools yourself in chat.">
          <Toggle checked={agent.delegation} disabled={busy} label="ALFRED may hand it work" onChange={(v) => void save({ delegation: v }, v ? 'ALFRED can hand it work again.' : 'ALFRED won’t hand it work.')} />
        </Row>
      )}
    </div>
  );
}

function TaskBox({ agent }: { agent: Agent }) {
  const [task, setTask] = useState('');
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<AgentReport | null>(null);
  const send = async () => {
    setBusy(true);
    setReport(null);
    try {
      setReport(await workforceApi.task(agent.id, task.trim()));
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      <textarea
        className="jos-input min-h-[70px]"
        maxLength={1500}
        aria-label={`Task for ${agent.name}`}
        placeholder="e.g. Which orders are late, and why?"
        value={task}
        onChange={(e) => setTask(e.target.value)}
      />
      <div className="flex items-center gap-3 mt-2">
        <button type="button" className="jos-btn jos-btn-primary" disabled={busy || !task.trim() || agent.state !== 'working' || !agent.delegation} onClick={() => void send()}>
          <Send size={14} /> {busy ? 'Working…' : 'Give the task'}
        </button>
        <span className="text-[12px]" style={faint}>It uses only its own tools. Anything that changes something still goes to Approvals.</span>
      </div>
      {report && (
        <div className="mt-3 px-4 py-3 rounded-xl text-[14px] whitespace-pre-wrap" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text)' }} data-testid="task-report">
          {report.ok ? report.report : <span style={{ color: 'var(--color-error)' }}>{report.error || 'It couldn’t finish.'}</span>}
          <div className="text-[12px] mt-2" style={faint}>
            {report.tools.length ? `Used ${report.tools.join(', ')}` : 'Used no tools'} · {report.turns} step{report.turns === 1 ? '' : 's'} · {money(report.cost)}
          </div>
        </div>
      )}
    </div>
  );
}

function AgentDetail({ agent, colors, onSaved }: { agent: Agent; colors: string[]; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const p = agent.performance;
  const rate = p.approval_rate === null ? '—' : `${Math.round(p.approval_rate * 100)}%`;
  const limit = agent.monthly_usd > 0 ? ` of ${money(agent.monthly_usd)} a month` : '';
  return (
    <div className="grid gap-4" data-testid="agent-detail">
      <Panel
        title={
          <span className="flex items-center gap-3">
            <Initial agent={agent} size={40} />
            <span>
              <span className="block text-[18px]">{agent.name}</span>
              <span className="block text-[13px] font-normal" style={soft}>{agent.title}</span>
            </span>
          </span>
        }
        aside={
          <div className="flex items-center gap-2">
            <Badge agent={agent} />
            <button type="button" className="jos-btn !h-8" onClick={() => setEditing((v) => !v)}>
              <Pencil size={13} /> {editing ? 'Done' : 'Edit'}
            </button>
          </div>
        }
      >
        {agent.state === 'off' && (
          <p className="text-[14px] mb-3" style={soft}>
            Its module is off in this workspace. <Link className="underline" to="/modules">Switch it on</Link> to give it work.
          </p>
        )}
        {agent.state === 'needs_setup' && (
          <p className="text-[14px] mb-3" style={soft}>
            On, but not connected yet, so it has no tools. <Link className="underline" to="/integrations">Connect it</Link>.
          </p>
        )}
        {editing ? (
          <EditForm agent={agent} colors={colors} onSaved={onSaved} />
        ) : (
          <>
            {agent.note && <p className="text-[14px] mb-3 italic" style={soft}>“{agent.note}”</p>}
            <ul className="grid gap-1 text-[14px] list-disc pl-5" style={{ color: 'var(--color-text)' }}>
              {agent.duties.map((d) => <li key={d}>{d}</li>)}
            </ul>
          </>
        )}
      </Panel>

      <Panel title="Last 30 days">
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-4">
          <Stat label="Tool uses" value={String(p.tool_calls)} />
          <Stat label="Tasks done" value={`${p.tasks - p.tasks_failed}/${p.tasks}`} />
          <Stat label="Proposals approved" value={rate} />
          <Stat label="Waiting for you" value={String(p.waiting)} />
          <Stat label={`AI cost${limit}`} value={money(p.spent_usd)} />
        </div>
        <p className="text-[12px] mt-3" style={faint}>
          Last active {ago(p.last_active)}
          {p.tool_failures ? ` · ${p.tool_failures} tool error${p.tool_failures === 1 ? '' : 's'}` : ''}
          {p.rejected ? ` · ${p.rejected} proposal${p.rejected === 1 ? '' : 's'} rejected` : ''}
        </p>
      </Panel>

      {agent.id !== 'alfred' && (
        <Panel title="Give it a task">
          {agent.delegation ? <TaskBox agent={agent} /> : <Empty>You’ve stopped handing it work. Switch that back on under Edit.</Empty>}
        </Panel>
      )}

      <Panel title="What it may do">
        <Perms agent={agent} />
      </Panel>

      <Panel title={<span className="flex items-center gap-2"><Wrench size={15} /> Tools ({agent.tools.length})</span>}>
        {agent.tools.length === 0 ? <Empty>No tools until its module is on and connected.</Empty> : (
          <ul className="grid gap-2">
            {agent.tools.map((t) => (
              <li key={t.name} className="text-[13px]">
                <code style={{ color: 'var(--color-text)' }}>{t.name}</code>
                <span className="block" style={faint}>{t.description}</span>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel title="History">
        {agent.recent.length === 0 ? <Empty>Nothing yet.</Empty> : (
          <ul className="grid gap-2" data-testid="agent-history">
            {agent.recent.map((e, i) => (
              <li key={`${e.at}-${i}`} className="text-[13px] flex gap-3">
                <span className="shrink-0 w-24" style={faint}>{ago(e.at)}</span>
                <span style={{ color: e.ok === false ? 'var(--color-error)' : 'var(--color-text-secondary)' }}>
                  {entryText(e)}
                  {e.kind === 'task' && e.report && <span className="block mt-0.5" style={faint}>{e.report.slice(0, 200)}</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

export function WorkforcePage() {
  const generation = useModules((s) => s.generation);
  const [team, setTeam] = useState<Workforce | null>(null);
  const [selected, setSelected] = useState('alfred');

  const load = useCallback(async () => {
    try {
      setTeam(await workforceApi.get());
    } catch (e) {
      toast.error(errorText(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, generation]);

  const agent = team?.agents.find((a) => a.id === selected) ?? team?.agents[0];

  return (
    <Page
      wide
      label="Operate"
      title="Workforce"
      intro={
        team
          ? `ALFRED and the departments working in ${team.workspace.name}. Each one has its own tools, rules and budget. ALFRED hands them work and checks what comes back; anything that changes something still waits for your approval.`
          : 'ALFRED and the departments working in this workspace.'
      }
    >
      {team === null ? <Empty>Loading…</Empty> : (
        <div className="mt-6 grid gap-5 lg:grid-cols-[280px_1fr]">
          <nav className="grid gap-2 content-start" aria-label="Agents">
            {team.agents.map((a) => (
              <button
                key={a.id}
                type="button"
                className="jos-panel px-3 py-2.5 flex items-center gap-3 text-left cursor-pointer"
                style={{ outline: a.id === agent?.id ? `1px solid ${COLOR[a.color] ?? COLOR.ice}` : 'none', opacity: a.state === 'off' ? 0.6 : 1 }}
                aria-current={a.id === agent?.id ? 'true' : undefined}
                onClick={() => setSelected(a.id)}
              >
                <Initial agent={a} />
                <span className="min-w-0 flex-1">
                  <span className="block text-[14px] truncate" style={{ color: 'var(--color-text)' }}>{a.name}</span>
                  <span className="block text-[12px] truncate" style={faint}>{a.title}</span>
                </span>
                <Badge agent={a} />
              </button>
            ))}
          </nav>
          {agent && <AgentDetail key={agent.id} agent={agent} colors={team.colors} onSaved={() => void load()} />}
        </div>
      )}
    </Page>
  );
}
