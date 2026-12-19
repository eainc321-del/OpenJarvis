import { useLocation, useNavigate } from 'react-router';
import { Lock } from 'lucide-react';
import { IntelligenceCore } from '../core/IntelligenceCore';
import { useCoreState } from '../core/core-state';
import { useProfile } from '../personal/profile';
import { Avatar } from './Avatar';
import { useModules, isOn } from '../modules/state';
import { NAV, shownInHosted } from './nav';
import { useHosted } from '../hosted/session';
import { WorkspaceSwitcher } from './WorkspaceSwitcher';

export function Rail() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const coreState = useCoreState();
  const profile = useProfile((s) => s.profile);
  const assistantName = useProfile((s) => s.assistantName);
  const modules = useModules((s) => s.modules);
  const hosted = useHosted((s) => s.phase === 'signed-in');
  const isOwner = useHosted((s) => !!s.me?.owner);
  const signedIn = useHosted((s) => (s.phase === 'signed-in' ? s.me?.email ?? '' : ''));
  const pending = useModules((s) => s.pending);
  const unread = useModules((s) => s.unread);

  return (
    <aside
      className="relative z-20 hidden md:flex flex-col shrink-0 h-full"
      style={{
        width: 248,
        background: 'linear-gradient(180deg, rgba(13,19,25,0.92), rgba(10,15,20,0.92))',
        borderRight: '1px solid var(--color-border)',
      }}
    >
      <div className="flex items-center gap-2.5 px-5 h-[60px] shrink-0">
        <IntelligenceCore state={coreState} size={30} compact />
        <span className="text-[16px] font-semibold tracking-tight truncate" style={{ color: 'var(--color-text)' }}>
          {assistantName}
        </span>
        <span
          className="jos-mono text-[12px] px-1.5 rounded-md"
          style={{ color: 'var(--color-accent)', border: '1px solid var(--color-border)' }}
        >
          OS
        </span>
      </div>

      <WorkspaceSwitcher />

      <nav className="flex-1 overflow-y-auto px-3 pb-3" aria-label="Main">
        {NAV.map((section) => {
          const items = section.items.filter(
            (i) => (!i.module || isOn(modules, i.module)) && (!hosted || shownInHosted(i.path, isOwner)),
          );
          if (items.length === 0) return null;
          return (
          <div key={section.title} className="mt-4 first:mt-2">
            <div className="jos-label px-3 pb-1.5">{section.title}</div>
            <div className="flex flex-col gap-0.5 pl-3">
              {items.map((item) => {
                const active = pathname === item.path;
                return (
                  <button
                    key={item.path}
                    type="button"
                    data-active={active}
                    aria-current={active ? 'page' : undefined}
                    onClick={() => navigate(item.path)}
                    className="jos-nav-item -ml-3"
                    style={{ width: 'calc(100% + 12px)' }}
                  >
                    <item.icon
                      size={17}
                      strokeWidth={1.75}
                      style={{ color: active ? 'var(--color-accent)' : undefined }}
                    />
                    {item.label}
                    {((item.badge === 'approvals' && pending > 0) || (item.badge === 'notifications' && unread > 0)) && (
                      <span
                        className="ml-auto jos-mono text-[12px] min-w-[22px] h-[20px] px-1.5 rounded-full grid place-items-center"
                        style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}
                        aria-label={item.badge === 'approvals' ? `${pending} waiting` : `${unread} unread`}
                      >
                        {item.badge === 'approvals' ? pending : unread}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
          );
        })}
      </nav>

      {profile && (
        <button
          type="button"
          onClick={() => navigate(signedIn ? '/sharing' : '/assistant')}
          className="flex items-center gap-3 px-4 py-3 shrink-0 text-left cursor-pointer hover:bg-[rgba(128,220,232,0.04)]"
          style={{ borderTop: '1px solid var(--color-border)' }}
          title="Your name and assistant settings"
        >
          <Avatar name={signedIn || profile.display_name} color="#80DCE8" size={34} />
          <div className="flex-1 min-w-0">
            <div className="text-[14px] truncate" style={{ color: 'var(--color-text)' }}>
              {signedIn || profile.display_name}
            </div>
            <div className="flex items-center gap-1.5 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
              <Lock size={11} /> {signedIn ? 'Shared ALFRED' : 'Private to this computer'}
            </div>
          </div>
        </button>
      )}
    </aside>
  );
}
