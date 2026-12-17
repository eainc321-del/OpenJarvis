import { useLocation } from 'react-router';
import { Command } from 'lucide-react';
import { useAppStore } from '../../lib/store';
import { CORE_STATES, useCoreState } from '../core/core-state';
import { useCurrentWorkspace } from '../workspace/session';
import { titleFor } from './nav';

const STATE_COLOR: Record<string, string> = {
  idle: 'var(--color-accent)',
  listening: 'var(--color-accent)',
  thinking: 'var(--color-accent)',
  speaking: 'var(--color-success)',
  approval: 'var(--color-warning)',
  error: 'var(--color-error)',
};

export function TopBar({ apiReachable }: { apiReachable: boolean | null }) {
  const { pathname } = useLocation();
  const workspace = useCurrentWorkspace();
  const coreState = useCoreState();
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const hint = CORE_STATES.find((s) => s.id === coreState)?.hint ?? '';

  return (
    <header
      className="relative z-10 flex items-center gap-4 h-[60px] shrink-0 pl-6 pr-[104px]"
      style={{ borderBottom: '1px solid var(--color-border)', background: 'rgba(9,13,18,0.55)', backdropFilter: 'blur(12px)' }}
    >
      <div className="flex items-center gap-2.5 min-w-0 text-[14px]">
        {workspace && (
          <>
            <span className="jos-dot" style={{ background: workspace.accent }} />
            <span className="truncate" style={{ color: 'var(--color-text-secondary)' }}>{workspace.name}</span>
            <span style={{ color: 'var(--color-text-tertiary)' }}>/</span>
          </>
        )}
        <span className="font-medium truncate" style={{ color: 'var(--color-text)' }}>{titleFor(pathname)}</span>
      </div>

      <div className="ml-auto flex items-center gap-2.5">
        <span
          className="hidden lg:flex items-center gap-2 h-8 px-3 rounded-full text-[13px]"
          style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}
        >
          <span className="jos-dot" style={{ background: STATE_COLOR[coreState], width: 7, height: 7 }} />
          {hint}
        </span>
        <span
          className="flex items-center gap-2 h-8 px-3 rounded-full text-[13px]"
          style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}
          title={apiReachable === false ? 'The OpenJarvis server is not reachable' : 'Connected to the OpenJarvis server'}
        >
          <span
            className="jos-dot"
            style={{
              width: 7,
              height: 7,
              background: apiReachable === false ? 'var(--color-error)' : apiReachable ? 'var(--color-success)' : 'var(--color-text-tertiary)',
            }}
          />
          {apiReachable === false ? 'Server offline' : apiReachable ? 'Local server' : 'Checking…'}
        </span>
        <button
          type="button"
          onClick={() => setCommandPaletteOpen(true)}
          className="flex items-center gap-1.5 h-8 px-3 rounded-full text-[13px] cursor-pointer hover:bg-[rgba(128,220,232,0.06)]"
          style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}
          title="Command palette"
        >
          <Command size={13} />K
        </button>
      </div>
    </header>
  );
}
