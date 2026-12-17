import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { Briefcase, Check, ChevronsUpDown, Lock, Plus, Settings2, User } from 'lucide-react';
import { toast } from 'sonner';
import { activeWorkspace, useModules } from '../modules/state';
import { useProfile } from '../personal/profile';
import { errorText } from '../ui/page';

/** Pick which workspace ALFRED works in. Personal is always there. */
export function WorkspaceSwitcher() {
  const navigate = useNavigate();
  const workspaces = useModules((s) => s.workspaces);
  const current = useModules(activeWorkspace);
  const switchTo = useModules((s) => s.switchTo);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);

  if (!current) return null;

  const pick = async (id: string) => {
    setOpen(false);
    if (id === current.id) return;
    try {
      await switchTo(id);
      void reloadPrompts();
      const name = workspaces.find((w) => w.id === id)?.name ?? '';
      toast(`Now working in ${name}`);
      navigate('/');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const Icon = current.kind === 'personal' ? User : Briefcase;

  return (
    <div ref={box} className="relative px-3 pt-1 pb-2">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`Workspace: ${current.name}. Change workspace`}
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center gap-2.5 h-11 px-3 rounded-xl text-left cursor-pointer hover:bg-[rgba(128,220,232,0.06)]"
        style={{ border: '1px solid var(--color-border)', background: 'rgba(17,25,32,0.6)' }}
        data-testid="workspace-switcher"
      >
        <Icon size={16} style={{ color: current.kind === 'personal' ? 'var(--color-success)' : 'var(--color-accent)' }} />
        <span className="flex-1 min-w-0">
          <span className="block text-[14px] truncate" style={{ color: 'var(--color-text)' }}>{current.name}</span>
          <span className="block text-[11px]" style={{ color: 'var(--color-text-tertiary)' }}>
            {current.kind === 'personal' ? 'Private workspace' : 'Business workspace'}
          </span>
        </span>
        <ChevronsUpDown size={14} style={{ color: 'var(--color-text-tertiary)' }} />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="Workspaces"
          className="absolute left-3 right-3 top-full mt-1 z-50 rounded-xl p-1.5 shadow-xl"
          style={{ background: '#111920', border: '1px solid var(--color-border)' }}
        >
          {workspaces.map((w) => (
            <button
              key={w.id}
              type="button"
              role="option"
              aria-selected={w.id === current.id}
              onClick={() => void pick(w.id)}
              className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-[14px] cursor-pointer hover:bg-[rgba(128,220,232,0.08)]"
              style={{ color: 'var(--color-text)' }}
            >
              {w.kind === 'personal' ? <Lock size={14} style={{ color: 'var(--color-success)' }} /> : <Briefcase size={14} style={{ color: 'var(--color-accent)' }} />}
              <span className="flex-1 truncate">{w.name}</span>
              {w.pending > 0 && (
                <span className="jos-mono text-[11px] px-1.5 rounded-full" style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}>{w.pending}</span>
              )}
              {w.id === current.id && <Check size={14} style={{ color: 'var(--color-accent)' }} />}
            </button>
          ))}
          <div className="my-1" style={{ borderTop: '1px solid var(--color-border-subtle)' }} />
          <button
            type="button"
            onClick={() => { setOpen(false); navigate('/workspaces?new=1'); }}
            className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-[14px] cursor-pointer hover:bg-[rgba(128,220,232,0.08)]"
            style={{ color: 'var(--color-text-secondary)' }}
          >
            <Plus size={14} /> New business workspace
          </button>
          <button
            type="button"
            onClick={() => { setOpen(false); navigate('/workspaces'); }}
            className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-[14px] cursor-pointer hover:bg-[rgba(128,220,232,0.08)]"
            style={{ color: 'var(--color-text-secondary)' }}
          >
            <Settings2 size={14} /> Manage workspaces
          </button>
        </div>
      )}
    </div>
  );
}
