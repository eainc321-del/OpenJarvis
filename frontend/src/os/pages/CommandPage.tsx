import { useEffect, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router';
import { ArrowUp, Bot, Mic, Lock, MessageSquare, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import {
  fetchManagedAgents,
  fetchPendingApprovals,
  type ManagedAgent,
  type PendingApproval,
} from '../../lib/api';
import { useAppStore } from '../../lib/store';
import { IntelligenceCore } from '../core/IntelligenceCore';
import { CORE_STATES, useCoreState, useCoreStore } from '../core/core-state';
import { setPendingDraft } from '../draft';
import { ContextCard } from '../executive/ContextCard';
import { personalApi, voiceLabel, type AssistantSettings } from '../personal/api';
import { useProfile } from '../personal/profile';

function greeting(date = new Date()): string {
  const h = date.getHours();
  if (h < 5) return 'Good evening';
  if (h < 12) return 'Good morning';
  if (h < 18) return 'Good afternoon';
  return 'Good evening';
}

function Panel({ title, icon, children, action }: { title: string; icon: ReactNode; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="jos-panel p-5 jos-enter">
      <header className="flex items-center gap-2.5 mb-3.5">
        <span style={{ color: 'var(--color-accent)' }}>{icon}</span>
        <h2 className="jos-label" style={{ color: 'var(--color-text-secondary)' }}>{title}</h2>
        <span className="ml-auto">{action}</span>
      </header>
      {children}
    </section>
  );
}

function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: string }) {
  return (
    <div className="flex items-baseline justify-between py-1.5">
      <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>{label}</span>
      <span className="text-[15px] font-medium tabular-nums" style={{ color: tone ?? 'var(--color-text)' }}>{value}</span>
    </div>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-[14px] leading-relaxed" style={{ color: 'var(--color-text-tertiary)' }}>{children}</p>;
}

export function CommandPage() {
  const navigate = useNavigate();
  const profile = useProfile((s) => s.profile);
  const assistantName = useProfile((s) => s.assistantName);
  const [assistant, setAssistant] = useState<AssistantSettings | null>(null);
  const [elevenKey, setElevenKey] = useState(true);
  useEffect(() => {
    personalApi.elevenlabsStatus().then((r) => setElevenKey(r.configured)).catch(() => {});
  }, []);
  const coreState = useCoreState();
  const preview = useCoreStore((s) => s.preview);
  const setPreview = useCoreStore((s) => s.setPreview);
  const conversations = useAppStore((s) => s.conversations);
  const serverInfo = useAppStore((s) => s.serverInfo);
  const createConversation = useAppStore((s) => s.createConversation);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const [agents, setAgents] = useState<ManagedAgent[] | null>(null);
  const [approvals, setApprovals] = useState<PendingApproval[] | null>(null);
  const [prompt, setPrompt] = useState('');
  const [coreSize, setCoreSize] = useState(() => (window.innerHeight < 820 ? 300 : 380));

  useEffect(() => {
    fetchManagedAgents().then(setAgents).catch(() => setAgents([]));
    fetchPendingApprovals().then(setApprovals).catch(() => setApprovals([]));
    personalApi.settings().then((r) => setAssistant(r.settings)).catch(() => {});
  }, []);

  useEffect(() => {
    const onResize = () => setCoreSize(window.innerHeight < 820 ? 300 : 380);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const text = prompt.trim();
    if (!text) return;
    createConversation(selectedModel);
    setPendingDraft(text);
    navigate('/chat');
  };

  const talk = () => {
    createConversation(selectedModel);
    navigate('/chat?talk=1');
  };

  const firstName = profile?.display_name.split(/\s+/)[0];
  const hint = CORE_STATES.find((s) => s.id === coreState)?.hint ?? '';
  const running = agents?.filter((a) => a.status === 'running').length ?? 0;
  const attention = agents?.filter((a) => ['error', 'needs_attention', 'stalled', 'budget_exceeded'].includes(a.status)).length ?? 0;

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[1400px] px-6 lg:px-10 py-8 grid gap-6 xl:grid-cols-[300px_minmax(0,1fr)_300px]">
        {/* Left column */}
        <div className="flex flex-col gap-5 order-2 xl:order-1">
          <Panel
            title="Assistant"
            icon={<SlidersHorizontal size={15} />}
            action={<button type="button" className="text-[13px] cursor-pointer hover:underline" style={{ color: 'var(--color-accent)' }} onClick={() => navigate('/assistant')}>Edit</button>}
          >
            <Stat label="Name" value={assistantName} />
            <Stat label="Tone" value={<span className="capitalize">{assistant?.personality.formality ?? '—'}</span>} />
            <Stat label="Voice" value={assistant ? voiceLabel(assistant, elevenKey) : '—'} />
            <Stat label="Chats" value={conversations.length} />
          </Panel>
          <Panel title="Intelligence" icon={<MessageSquare size={15} />}>
            <Stat label="Engine" value={serverInfo?.engine || '—'} />
            <Stat label="Model" value={<span className="truncate max-w-[150px] inline-block align-bottom">{selectedModel || serverInfo?.model || '—'}</span>} />
            <p className="mt-2 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
              Choose the AI provider, voice and personality in Assistant settings.
            </p>
          </Panel>
        </div>

        {/* Centre: the core */}
        <div className="flex flex-col items-center order-1 xl:order-2 min-w-0">
          <div className="text-center jos-enter">
            <div className="jos-label">{assistantName} · Command</div>
            <h1 className="mt-2 text-[30px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>
              {greeting()}{firstName ? `, ${firstName}` : ''}.
            </h1>
          </div>

          <div className="relative my-2">
            <IntelligenceCore state={coreState} size={coreSize} />
          </div>

          <div className="flex items-center gap-2 text-[14px] -mt-2 mb-5" aria-live="polite" style={{ color: 'var(--color-text-secondary)' }}>
            <span className="jos-mono text-[12px] tracking-[0.14em] uppercase" style={{ color: 'var(--color-accent)' }}>{coreState}</span>
            <span style={{ color: 'var(--color-text-tertiary)' }}>·</span>
            {hint}
          </div>

          <form onSubmit={submit} className="w-full max-w-[640px]">
            <div
              className="flex items-center gap-2 pl-5 pr-2 h-[56px] rounded-2xl transition-colors focus-within:border-[rgba(128,220,232,0.45)]"
              style={{ background: 'rgba(17,25,32,0.85)', border: '1px solid var(--color-border)', boxShadow: 'var(--shadow-md)' }}
            >
              <input
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder={`Ask ${assistantName} anything…`}
                aria-label="Ask the assistant"
                className="flex-1 bg-transparent outline-none text-[16px]"
                style={{ color: 'var(--color-text)' }}
              />
              {assistant?.voice.enabled !== false && (
                <button
                  type="button"
                  onClick={talk}
                  className="h-10 px-3 rounded-xl flex items-center gap-2 cursor-pointer text-[14px] transition-colors hover:bg-[rgba(128,220,232,0.08)]"
                  style={{ color: 'var(--color-accent)', border: '1px solid var(--color-border)' }}
                  aria-label={`Talk to ${assistantName}`}
                  title={`Talk to ${assistantName}`}
                >
                  <Mic size={16} />
                  Talk
                </button>
              )}
              <button
                type="submit"
                disabled={!prompt.trim()}
                className="w-10 h-10 rounded-xl flex items-center justify-center cursor-pointer disabled:cursor-default disabled:opacity-40"
                style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
                aria-label="Open in chat"
              >
                <ArrowUp size={18} />
              </button>
            </div>
          </form>

          {/* Design review: preview each state of the core */}
          <div className="mt-6 flex flex-wrap items-center justify-center gap-1.5" role="group" aria-label="Preview core states">
            <span className="jos-label w-full text-center mb-1">Preview core states</span>
            {CORE_STATES.map((s) => {
              const active = preview === s.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setPreview(active ? null : s.id)}
                  className="h-8 px-3 rounded-full text-[13px] cursor-pointer transition-colors"
                  style={{
                    border: `1px solid ${active ? 'rgba(128,220,232,0.45)' : 'var(--color-border)'}`,
                    background: active ? 'rgba(128,220,232,0.1)' : 'transparent',
                    color: active ? 'var(--color-text)' : 'var(--color-text-secondary)',
                  }}
                >
                  {s.label}
                </button>
              );
            })}
            {preview && (
              <button type="button" onClick={() => setPreview(null)} className="h-8 px-3 text-[13px] cursor-pointer underline-offset-4 hover:underline" style={{ color: 'var(--color-text-tertiary)' }}>
                Live
              </button>
            )}
          </div>
        </div>

        {/* Right column */}
        <div className="flex flex-col gap-5 order-3">
          <ContextCard />
          <Panel
            title="Agents"
            icon={<Bot size={15} />}
            action={<button type="button" className="text-[13px] cursor-pointer hover:underline" style={{ color: 'var(--color-accent)' }} onClick={() => navigate('/agents')}>Open</button>}
          >
            {agents === null ? (
              <Empty>Loading…</Empty>
            ) : agents.length === 0 ? (
              <Empty>No agents yet. Create one to run tasks in the background.</Empty>
            ) : (
              <>
                <Stat label="Configured" value={agents.length} />
                <Stat label="Running now" value={running} tone={running ? 'var(--color-success)' : undefined} />
                <Stat label="Need attention" value={attention} tone={attention ? 'var(--color-warning)' : undefined} />
              </>
            )}
          </Panel>
          <Panel title="Approvals" icon={<ShieldCheck size={15} />}>
            {approvals === null ? (
              <Empty>Loading…</Empty>
            ) : approvals.length === 0 ? (
              <Empty>Nothing is waiting for you. Actions that spend money or contact customers will queue here first.</Empty>
            ) : (
              <ul className="flex flex-col gap-2">
                {approvals.slice(0, 4).map((a) => (
                  <li key={a.id} className="text-[14px]" style={{ color: 'var(--color-text)' }}>
                    <span className="jos-dot inline-block mr-2 align-middle" style={{ background: 'var(--color-warning)' }} />
                    {a.description || a.action_type}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Privacy" icon={<Lock size={15} />}>
            <Empty>
              This copy is yours alone. Chats, memory and settings are stored on this computer and aren't shared with anyone else.
 If you use a cloud AI model, what you send it goes to that provider.
            </Empty>
          </Panel>
        </div>
      </div>
    </div>
  );
}
