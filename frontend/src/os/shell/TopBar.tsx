import { useLocation, useNavigate } from 'react-router';
import { Bell, Command } from 'lucide-react';
import { useModules } from '../modules/state';
import { useAppStore } from '../../lib/store';
import { CORE_STATES, useCoreState } from '../core/core-state';
import { titleFor } from './nav';

const STATE_COLOR: Record<string, string> = {
  idle: 'var(--color-accent)',
  listening: 'var(--color-accent)',
  thinking: 'var(--color-accent)',
  speaking: 'var(--color-success)',
  researching: 'var(--color-accent)',
  executing: 'var(--color-accent)',
  approval: 'var(--color-warning)',
  done: 'var(--color-success)',
  error: 'var(--color-error)',
  offline: 'var(--color-text-tertiary)',
};

export function TopBar({ apiReachable }: { apiReachable: boolean | null }) {
  const { pathname } = useLocation();
  const coreState = useCoreState();
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const navigate = useNavigate();
  const unread = useModules((s) => s.unread);
  const hint = CORE_STATES.find((s) => s.id === coreState)?.hint ?? '';

  return (
    <header
      className="relative z-10 flex items-center gap-4 h-[60px] shrink-0 pl-6 pr-[104px]"
      style={{ borderBottom: '1px solid var(--color-border)', background: 'rgba(9,13,18,0.55)', backdropFilter: 'blur(12px)' }}
    >
      <div className="flex items-center gap-2.5 min-w-0 text-[14px]">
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
          title={apiReachable === false ? 'The ALFRED server is not reachable' : 'Connected to the ALFRED server'}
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
          onClick={() => navigate('/notifications')}
          className="relative grid place-items-center h-8 w-8 rounded-full cursor-pointer hover:bg-[rgba(128,220,232,0.06)]"
          style={{ border: '1px solid var(--color-border)', color: unread > 0 ? 'var(--color-accent)' : 'var(--color-text-secondary)' }}
          aria-label={unread > 0 ? `Notifications: ${unread} unread` : 'Notifications'}
          title="Notifications"
        >
          <Bell size={14} />
          {unread > 0 && (
            <span
              className="absolute -top-1 -right-1 jos-mono text-[10px] min-w-[16px] h-[16px] px-1 rounded-full grid place-items-center"
              style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
            >
              {unread > 99 ? '99+' : unread}
            </span>
          )}
        </button>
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
