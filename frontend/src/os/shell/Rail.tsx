import { useLocation, useNavigate } from 'react-router';
import { LogOut } from 'lucide-react';
import { IntelligenceCore } from '../core/IntelligenceCore';
import { useCoreState } from '../core/core-state';
import { useSession } from '../workspace/session';
import { Avatar } from './Avatar';
import { NAV } from './nav';
import { WorkspaceSwitcher } from './WorkspaceSwitcher';

export function Rail() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const coreState = useCoreState();
  const user = useSession((s) => s.user);
  const signOutProfile = useSession((s) => s.signOutProfile);

  return (
    <aside
      className="relative z-20 hidden md:flex flex-col shrink-0 h-full"
      style={{
        width: 256,
        background: 'linear-gradient(180deg, rgba(13,19,25,0.92), rgba(10,15,20,0.92))',
        borderRight: '1px solid var(--color-border)',
      }}
    >
      <div className="flex items-center gap-2.5 px-5 h-[60px] shrink-0">
        <IntelligenceCore state={coreState} size={30} compact />
        <span className="text-[16px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>
          OpenJarvis
        </span>
        <span
          className="jos-mono text-[12px] px-1.5 rounded-md"
          style={{ color: 'var(--color-accent)', border: '1px solid var(--color-border)' }}
        >
          OS
        </span>
      </div>

      <div className="px-3 pb-3">
        <WorkspaceSwitcher />
      </div>

      <nav className="flex-1 overflow-y-auto px-3 pb-3" aria-label="Main">
        {NAV.map((section) => (
          <div key={section.title} className="mt-3 first:mt-1">
            <div className="jos-label px-3 pb-1.5">{section.title}</div>
            <div className="flex flex-col gap-0.5 pl-3">
              {section.items.map((item) => {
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
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {user && (
        <div
          className="flex items-center gap-3 px-4 py-3 shrink-0"
          style={{ borderTop: '1px solid var(--color-border)' }}
        >
          <Avatar name={user.display_name} color={user.avatar_color} size={34} />
          <div className="flex-1 min-w-0">
            <div className="text-[14px] truncate" style={{ color: 'var(--color-text)' }}>
              {user.display_name}
            </div>
            <div className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
              {user.is_admin ? 'Administrator' : 'Member'}
            </div>
          </div>
          <button
            type="button"
            onClick={() => void signOutProfile()}
            className="p-2 rounded-lg cursor-pointer hover:bg-[rgba(128,220,232,0.06)]"
            style={{ color: 'var(--color-text-tertiary)' }}
            title="Switch profile"
            aria-label="Switch profile"
          >
            <LogOut size={16} />
          </button>
        </div>
      )}
    </aside>
  );
}
