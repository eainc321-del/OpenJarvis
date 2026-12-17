import { useState, type ReactNode } from 'react';
import { ArrowRight, RefreshCw } from 'lucide-react';
import { IntelligenceCore } from '../core/IntelligenceCore';
import { Avatar } from '../shell/Avatar';
import { useSession } from './session';

function Frame({ children, coreState = 'idle' }: { children: ReactNode; coreState?: 'idle' | 'thinking' | 'error' }) {
  return (
    <div className="jos-root relative h-full w-full overflow-auto">
      <div className="jos-backdrop" aria-hidden="true" />
      <div className="relative z-10 min-h-full flex flex-col items-center justify-center px-6 py-12">
        <IntelligenceCore state={coreState} size={220} />
        <div className="w-full max-w-[460px] -mt-2 jos-enter">{children}</div>
      </div>
    </div>
  );
}

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="block text-[13px] mb-1.5" style={{ color: 'var(--color-text-secondary)' }}>{label}</span>
      {children}
      {hint && <span className="block text-[12px] mt-1.5" style={{ color: 'var(--color-text-tertiary)' }}>{hint}</span>}
    </label>
  );
}

export function LoadingScreen() {
  return (
    <Frame coreState="thinking">
      <p className="text-center text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>Starting up…</p>
    </Frame>
  );
}

export function OfflineScreen() {
  const boot = useSession((s) => s.boot);
  const error = useSession((s) => s.error);
  const skip = useSession((s) => s.continueWithoutWorkspaces);
  return (
    <Frame coreState="error">
      <div className="text-center">
        <h1 className="text-[24px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>
          Can't reach the OpenJarvis server
        </h1>
        <p className="mt-2 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
          Start it with <code className="jos-mono text-[14px]">jarvis serve</code>, then try again.
          Workspaces need a server that includes the accounts module.
        </p>
        {error && (
          <p className="mt-3 jos-mono text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{error}</p>
        )}
        <div className="mt-6 flex items-center justify-center gap-3">
          <button type="button" className="jos-btn jos-btn-primary" onClick={() => void boot()}>
            <RefreshCw size={15} /> Try again
          </button>
          <button type="button" className="jos-btn" onClick={skip}>Continue without workspaces</button>
        </div>
      </div>
    </Frame>
  );
}

export function SetupScreen() {
  const status = useSession((s) => s.status);
  const completeSetup = useSession((s) => s.completeSetup);
  const [name, setName] = useState('');
  const [workspace, setWorkspace] = useState('');
  const [kind, setKind] = useState('general');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await completeSetup({ owner_name: name.trim(), workspace_name: workspace.trim(), workspace_kind: kind });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  };

  return (
    <Frame>
      <div className="text-center mb-7">
        <div className="jos-label">First-time setup</div>
        <h1 className="mt-2 text-[26px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>
          Set up your operating system
        </h1>
        <p className="mt-2 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
          You'll be the administrator. You can add family members and more businesses afterwards.
        </p>
      </div>
      <form onSubmit={submit} className="jos-panel p-6 flex flex-col gap-4">
        <Field label="Your name">
          <input className="jos-input" value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} autoFocus />
        </Field>
        <Field label="First business workspace" hint="Each business gets its own workspace with separate chats, memory and settings.">
          <input
            className="jos-input"
            value={workspace}
            onChange={(e) => setWorkspace(e.target.value)}
            required
            maxLength={80}
            placeholder="e.g. Online store"
          />
        </Field>
        <Field label="Type of business">
          <select className="jos-input" value={kind} onChange={(e) => setKind(e.target.value)}>
            {(status?.workspace_kinds ?? [{ id: 'general', label: 'General' }]).map((k) => (
              <option key={k.id} value={k.id}>{k.label}</option>
            ))}
          </select>
        </Field>
        {error && <p className="text-[14px]" style={{ color: 'var(--color-error)' }}>{error}</p>}
        <button type="submit" className="jos-btn jos-btn-primary mt-1" disabled={busy || !name.trim() || !workspace.trim()}>
          {busy ? 'Setting up…' : 'Create workspace'} <ArrowRight size={15} />
        </button>
      </form>
    </Frame>
  );
}

export function ProfilePicker() {
  const profiles = useSession((s) => s.profiles);
  const chooseProfile = useSession((s) => s.chooseProfile);
  const [error, setError] = useState<string | null>(null);

  return (
    <Frame>
      <div className="text-center mb-7">
        <h1 className="text-[26px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>
          Who's using OpenJarvis?
        </h1>
        <p className="mt-2 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
          Each person sees only the workspaces they belong to.
        </p>
      </div>
      <div className="flex flex-col gap-2">
        {profiles.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => chooseProfile(p.id).catch((e) => setError(e instanceof Error ? e.message : String(e)))}
            className="jos-panel flex items-center gap-4 px-4 py-3.5 cursor-pointer text-left transition-colors hover:border-[rgba(128,220,232,0.25)]"
          >
            <Avatar name={p.display_name} color={p.avatar_color} size={40} />
            <span className="flex-1 text-[16px]" style={{ color: 'var(--color-text)' }}>{p.display_name}</span>
            <ArrowRight size={16} style={{ color: 'var(--color-text-tertiary)' }} />
          </button>
        ))}
      </div>
      {error && <p className="mt-4 text-center text-[14px]" style={{ color: 'var(--color-error)' }}>{error}</p>}
      <p className="mt-6 text-center text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
        Profiles separate data on a trusted device. Password and passkey sign-in arrive with cloud sync.
      </p>
    </Frame>
  );
}
