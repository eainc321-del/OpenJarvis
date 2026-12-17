import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { Check, ChevronsUpDown, Plus } from 'lucide-react';
import { useCurrentWorkspace, useSession } from '../workspace/session';
import { Avatar } from './Avatar';

const ROLE_LABEL: Record<string, string> = {
  owner: 'Owner',
  admin: 'Admin',
  operator: 'Operator',
  viewer: 'Viewer',
  auditor: 'Auditor',
};

export function WorkspaceSwitcher() {
  const navigate = useNavigate();
  const workspaces = useSession((s) => s.workspaces);
  const selectWorkspace = useSession((s) => s.selectWorkspace);
  const user = useSession((s) => s.user);
  const current = useCurrentWorkspace();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="w-full flex items-center gap-3 p-2.5 rounded-xl cursor-pointer transition-colors text-left"
        style={{ background: 'rgba(128,220,232,0.035)', border: '1px solid var(--color-border)' }}
      >
        {current ? (
          <Avatar name={current.name} color={current.accent} size={34} />
        ) : (
          <span className="w-[34px] h-[34px] rounded-[11px]" style={{ border: '1px dashed var(--color-border)' }} />
        )}
        <span className="flex-1 min-w-0">
          <span className="block text-[14px] font-medium truncate" style={{ color: 'var(--color-text)' }}>
            {current?.name ?? 'No workspace'}
          </span>
          <span className="block text-[12px] truncate" style={{ color: 'var(--color-text-tertiary)' }}>
            {current ? `${current.kind_label} · ${ROLE_LABEL[current.role ?? ''] ?? ''}` : 'Ask an admin to add you'}
          </span>
        </span>
        <ChevronsUpDown size={15} style={{ color: 'var(--color-text-tertiary)' }} />
      </button>

      {open && (
        <div
          role="listbox"
          className="absolute left-0 right-0 top-full mt-2 z-50 p-1.5 jos-panel jos-enter"
          style={{ background: 'rgba(17,25,32,0.97)', boxShadow: 'var(--shadow-lg)' }}
        >
          <div className="jos-label px-2.5 pt-1.5 pb-2">Your workspaces</div>
          {workspaces.map((w) => (
            <button
              key={w.id}
              role="option"
              aria-selected={w.id === current?.id}
              type="button"
              onClick={() => {
                selectWorkspace(w.id);
                setOpen(false);
              }}
              className="w-full flex items-center gap-3 px-2.5 py-2 rounded-lg cursor-pointer text-left hover:bg-[rgba(128,220,232,0.06)]"
            >
              <Avatar name={w.name} color={w.accent} size={28} />
              <span className="flex-1 min-w-0">
                <span className="block text-[14px] truncate" style={{ color: 'var(--color-text)' }}>{w.name}</span>
                <span className="block text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
                  {w.kind_label} · {ROLE_LABEL[w.role ?? ''] ?? ''}
                </span>
              </span>
              {w.id === current?.id && <Check size={15} style={{ color: 'var(--color-accent)' }} />}
            </button>
          ))}
          <div className="my-1.5 h-px" style={{ background: 'var(--color-border)' }} />
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              navigate('/workspaces');
            }}
            className="w-full flex items-center gap-3 px-2.5 py-2 rounded-lg cursor-pointer text-[14px] hover:bg-[rgba(128,220,232,0.06)]"
            style={{ color: 'var(--color-text-secondary)' }}
          >
            <Plus size={15} />
            {user?.is_admin ? 'New workspace or person' : 'Manage workspaces'}
          </button>
        </div>
      )}
    </div>
  );
}
