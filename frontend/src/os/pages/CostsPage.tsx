import { useCallback, useEffect, useState } from 'react';
import { Gauge } from 'lucide-react';
import { toast } from 'sonner';
import { dayTime, execApi, money, type CostReport, type CostSettings, type Spend } from '../executive/api';
import { Row, Toggle } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

const CLAUDE = ['claude-haiku-5-5', 'claude-sonnet-5-5', 'claude-opus-5-5'];
const TASK_LABEL: Record<string, string> = {
  quick: 'Quick replies',
  chat: 'Chat, tools, briefings',
  deep: 'Deep research, strategy',
  fallback: 'Local (over budget)',
};

function Meter({ label, s, warn }: { label: string; s: Spend; warn: number }) {
  const pct = Math.min(100, s.pct);
  const color = s.pct >= 100 ? 'var(--color-error)' : s.pct >= warn ? 'var(--color-warning)' : 'var(--color-accent)';
  return (
    <div className="jos-panel p-5" aria-label={`${label} spending`}>
      <div className="jos-label">{label}</div>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="text-[28px] font-semibold tabular-nums" style={{ color: 'var(--color-text)' }}>{money(s.spent)}</span>
        <span className="text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>{s.limit ? `of ${money(s.limit)}` : 'no limit'}</span>
      </div>
      <div className="mt-3 h-2 rounded-full overflow-hidden" style={{ background: 'rgba(128,220,232,0.1)' }} role="meter" aria-valuenow={s.pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, background: color }} />
      </div>
    </div>
  );
}

export function CostsPage() {
  const [r, setR] = useState<CostReport | null>(null);
  const load = useCallback(() => { execApi.costs().then(setR).catch((e) => toast.error(errorText(e))); }, []);
  useEffect(load, [load]);

  const save = async (c: Partial<CostSettings>) => {
    try {
      setR(await execApi.saveCosts(c));
      toast.success('Saved');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const allow = async () => {
    try {
      await execApi.allowToday();
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  if (!r) return <Page label="Settings" title="AI costs"><Empty>Loading…</Empty></Page>;
  const s = r.settings;
  const days = r.by_day.slice(-31);
  const top = Math.max(0.0001, ...days.map((d) => d.cost));

  return (
    <Page
      wide
      label="Settings"
      title={<span className="flex items-center gap-2.5"><Gauge size={24} style={{ color: 'var(--color-accent)' }} /> AI costs and models</span>}
      intro="Which Claude model answers what, what it has cost, and your limits. Local models on this PC cost nothing and aren't counted."
    >
      {r.status.over && (
        <div className="mt-5 p-4 rounded-xl flex flex-wrap items-center gap-3 text-[14px]" style={{ border: '1px solid var(--color-error)', color: 'var(--color-text)' }} role="alert">
          <span className="flex-1">
            {r.status.over === 'daily' ? "Today's" : "This month's"} limit is reached.{' '}
            {s.fallback ? `Alfred is answering with your local model (${s.fallback}).` : 'Cloud replies are paused until you allow more, raise the limit, or pick a local model below.'}
          </span>
          {r.status.over === 'daily' && <button type="button" className="jos-btn jos-btn-primary" onClick={() => void allow()}>Allow for the rest of today</button>}
        </div>
      )}
      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <Meter label="Today" s={r.status.today} warn={s.warn_pct} />
        <Meter label={`This month (${r.month})`} s={r.status.month} warn={s.warn_pct} />
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Panel title="Model routing">
          <Row label="Route by task" hint="Off: Alfred always uses the model picked in chat.">
            <Toggle checked={s.enabled} onChange={(v) => void save({ enabled: v })} label="Route by task" />
          </Row>
          {(['quick', 'chat', 'deep'] as const).map((k) => (
            <Row key={k} label={TASK_LABEL[k]} hint={k === 'quick' ? 'Short greetings and thanks.' : k === 'deep' ? 'Asked for research, strategy or a long analysis.' : 'Everything else.'}>
              <select className="jos-input w-full" value={s[k]} onChange={(e) => void save({ [k]: e.target.value })} aria-label={`Model for ${TASK_LABEL[k]}`} disabled={!s.enabled}>
                {[...new Set([s[k], ...CLAUDE])].map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            </Row>
          ))}
          <p className="mt-2 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>Health questions go to a local model when Health is set to stay private (the default, on the Health page). They aren't counted here.</p>
        </Panel>

        <Panel title="Limits">
          <Row label="Daily limit (USD)" hint="0: no daily limit.">
            <input className="jos-input w-[140px]" type="number" min={0} step={0.5} defaultValue={s.daily_usd} onBlur={(e) => Number(e.target.value) !== s.daily_usd && void save({ daily_usd: Number(e.target.value) })} aria-label="Daily limit" />
          </Row>
          <Row label="Monthly limit (USD)" hint="0: no monthly limit.">
            <input className="jos-input w-[140px]" type="number" min={0} step={1} defaultValue={s.monthly_usd} onBlur={(e) => Number(e.target.value) !== s.monthly_usd && void save({ monthly_usd: Number(e.target.value) })} aria-label="Monthly limit" />
          </Row>
          <Row label="Warn at" hint="A notification when spending passes this share of a limit.">
            <select className="jos-input w-[140px]" value={s.warn_pct} onChange={(e) => void save({ warn_pct: Number(e.target.value) })} aria-label="Warn at">
              {[50, 70, 80, 90].map((p) => <option key={p} value={p}>{p}%</option>)}
            </select>
          </Row>
          <Row label="When a limit is reached" hint="A local model keeps Alfred working for free. Without one, he pauses and asks.">
            <select className="jos-input w-full" value={s.fallback} onChange={(e) => void save({ fallback: e.target.value })} aria-label="Fallback model">
              <option value="">Pause and ask me</option>
              {r.local_models.map((m) => <option key={m} value={m}>Use {m} (local)</option>)}
            </select>
            {r.local_models.length === 0 && <p className="mt-1.5 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>No local models found. Install Ollama and a model to use one.</p>}
          </Row>
        </Panel>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Panel title="This month by task">
          {Object.keys(r.by_task).length === 0 ? <Empty>No cloud calls yet this month.</Empty> : (
            <table className="w-full text-[14px]">
              <thead><tr className="jos-label text-left"><th className="py-1.5 font-normal">Task</th><th className="font-normal text-right">Calls</th><th className="font-normal text-right">Cost</th></tr></thead>
              <tbody>
                {Object.entries(r.by_task).map(([k, v]) => (
                  <tr key={k} style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <td className="py-2" style={{ color: 'var(--color-text)' }}>{TASK_LABEL[k] ?? k}</td>
                    <td className="text-right tabular-nums" style={{ color: 'var(--color-text-secondary)' }}>{v.calls}</td>
                    <td className="text-right tabular-nums" style={{ color: 'var(--color-text)' }}>{money(v.cost)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {Object.keys(r.by_model).length > 0 && (
            <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
              By model: {Object.entries(r.by_model).map(([m, v]) => `${m} ${money(v.cost)}`).join(' · ')}
            </p>
          )}
        </Panel>
        <Panel title="Daily spend">
          {days.length === 0 ? <Empty>Nothing yet.</Empty> : (
            <div className="flex items-end gap-1 h-[120px]" aria-label="Spend per day">
              {days.map((d) => (
                <div key={d.day} className="flex-1 min-w-[6px] rounded-t" title={`${d.day}: ${money(d.cost)}`} style={{ height: `${Math.max(3, (100 * d.cost) / top)}%`, background: 'var(--color-accent)', opacity: 0.75 }} />
              ))}
            </div>
          )}
        </Panel>
      </div>

      <div className="mt-5">
        <Panel title="Recent calls">
          {r.recent.length === 0 ? <Empty>No cloud calls yet this month.</Empty> : (
            <table className="w-full text-[14px]">
              <thead><tr className="jos-label text-left"><th className="py-1.5 font-normal">When</th><th className="font-normal">Model</th><th className="font-normal">Task</th><th className="font-normal text-right">Tokens</th><th className="font-normal text-right">Cost</th></tr></thead>
              <tbody>
                {r.recent.slice(0, 25).map((c) => (
                  <tr key={`${c.ts}${c.model}`} style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <td className="py-2" style={{ color: 'var(--color-text-tertiary)' }}>{dayTime(c.ts)}</td>
                    <td className="jos-mono text-[13px]" style={{ color: 'var(--color-text)' }}>{c.model}</td>
                    <td style={{ color: 'var(--color-text-secondary)' }}>{TASK_LABEL[c.task] ?? c.task}</td>
                    <td className="text-right tabular-nums" style={{ color: 'var(--color-text-secondary)' }}>{(c.prompt_tokens + c.completion_tokens).toLocaleString()}{c.estimated ? '*' : ''}</td>
                    <td className="text-right tabular-nums" style={{ color: 'var(--color-text)' }}>{money(c.cost)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
            * Estimated: streamed replies don't report tokens, so they're counted from the text length
            {r.estimated_share > 0 ? ` (${Math.round(r.estimated_share * 100)}% of this month's cost)` : ''}. Prices come from the {r.prices_from}.
          </p>
        </Panel>
      </div>
    </Page>
  );
}
