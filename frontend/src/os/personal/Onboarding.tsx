import { useState, type ReactNode } from 'react';
import { ArrowRight, RefreshCw } from 'lucide-react';
import { IntelligenceCore } from '../core/IntelligenceCore';
import { useProfile } from './profile';

function Frame({ children, coreState = 'idle' }: { children: ReactNode; coreState?: 'idle' | 'thinking' | 'error' }) {
  return (
    <div className="jos-root relative h-full w-full overflow-auto">
      <div className="jos-backdrop" aria-hidden="true" />
      <div className="relative z-10 min-h-full flex flex-col items-center justify-center px-6 py-12">
        <IntelligenceCore state={coreState} size={240} />
        <div className="w-full max-w-[440px] mt-2 jos-enter">{children}</div>
      </div>
    </div>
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
  const boot = useProfile((s) => s.boot);
  const skip = useProfile((s) => s.skip);
  const error = useProfile((s) => s.error);
  return (
    <Frame coreState="error">
      <div className="text-center">
        <h1 className="text-[24px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>
          Can't reach the OpenJarvis server
        </h1>
        <p className="mt-2 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
          Start it with <code className="jos-mono text-[14px]">jarvis serve</code>, then try again.
        </p>
        {error && <p className="mt-3 jos-mono text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{error}</p>}
        <div className="mt-6 flex items-center justify-center gap-3">
          <button type="button" className="jos-btn jos-btn-primary" onClick={() => void boot()}>
            <RefreshCw size={15} /> Try again
          </button>
          <button type="button" className="jos-btn" onClick={skip}>Continue anyway</button>
        </div>
      </div>
    </Frame>
  );
}

export function SetupScreen() {
  const setName = useProfile((s) => s.setName);
  const [name, setNameInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await setName(name.trim());
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  };

  return (
    <Frame>
      <div className="text-center mb-7">
        <h1 className="text-[26px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>
          Welcome. What should I call you?
        </h1>
        <p className="mt-2 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
          This copy of OpenJarvis is yours alone. Your chats, memory and settings stay on this computer.
        </p>
      </div>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <input
          className="jos-input h-12 text-[16px] text-center"
          value={name}
          onChange={(e) => setNameInput(e.target.value)}
          placeholder="Your name"
          aria-label="Your name"
          maxLength={60}
          autoFocus
          required
        />
        {error && <p className="text-[14px] text-center" style={{ color: 'var(--color-error)' }}>{error}</p>}
        <button type="submit" className="jos-btn jos-btn-primary h-12" disabled={busy || !name.trim()}>
          {busy ? 'Starting…' : 'Get started'} <ArrowRight size={15} />
        </button>
      </form>
    </Frame>
  );
}
