import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import { Briefcase, KeyRound, Lock, Pencil, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, workforceApi, type Workspace, type WorkspaceTemplate } from '../modules/api';
import { useModules } from '../modules/state';
import { useProfile } from '../personal/profile';
import { useHosted } from '../hosted/session';
import { Page, errorText } from '../ui/page';

function WorkspaceRow({ ws, onChanged }: { ws: Workspace; onChanged: (w: Workspace[], active: string) => void }) {
  const switchTo = useModules((s) => s.switchTo);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  // Shared hosted ALFRED: only admins rename, only the owner deletes.
  const myRole = useHosted((s) => (s.phase === 'signed-in' ? s.me?.workspaces.find((w) => w.id === ws.id)?.role ?? 'viewer' : 'owner'));
  const canRename = myRole === 'owner' || myRole === 'admin';
  const canDelete = myRole === 'owner';
  const [renaming, setRenaming] = useState(false);
  const [name, setName] = useState(ws.name);
  const [confirming, setConfirming] = useState(false);
  const personal = ws.kind === 'personal';

  const rename = async () => {
    try {
      const r = await modulesApi.renameWorkspace(ws.id, name.trim());
      onChanged(r.workspaces, r.active);
      setRenaming(false);
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const remove = async () => {
    try {
      const r = await modulesApi.deleteWorkspace(ws.id);
      onChanged(r.workspaces, r.active);
      void reloadPrompts();
      toast(`Deleted ${ws.name} and its keys`);
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  return (
    <div className="jos-panel p-5" data-workspace={ws.id}>
      <div className="flex flex-wrap items-center gap-4">
        <div className="grid place-items-center w-11 h-11 rounded-xl shrink-0" style={{ background: 'rgba(128,220,232,0.08)', color: personal ? 'var(--color-success)' : 'var(--color-accent)' }}>
          {personal ? <Lock size={19} /> : <Briefcase size={19} />}
        </div>
        <div className="flex-1 min-w-[220px]">
          {renaming ? (
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void rename(); }}>
              <input className="jos-input h-9 w-56" aria-label="Workspace name" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} autoFocus />
              <button type="submit" className="jos-btn jos-btn-primary" disabled={!name.trim()}>Save</button>
              <button type="button" className="jos-btn" onClick={() => { setRenaming(false); setName(ws.name); }}>Cancel</button>
            </form>
          ) : (
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[16px] font-medium" style={{ color: 'var(--color-text)' }}>{ws.name}</span>
              {ws.active && <span className="text-[12px] px-2 py-0.5 rounded-full" style={{ color: 'var(--color-accent)', border: '1px solid var(--color-border)' }}>Working here now</span>}
            </div>
          )}
          <p className="text-[14px] mt-0.5" style={{ color: 'var(--color-text-secondary)' }}>
            {personal ? 'Private: health, money and markets. Never shared with a business workspace.' : 'A business: its own shop, keys, approvals and history.'}
          </p>
          <p className="text-[13px] mt-1" style={{ color: 'var(--color-text-tertiary)' }}>
            {ws.modules_on.length ? `On: ${ws.modules_on.join(', ')}` : 'No modules on yet'}
            {ws.pending > 0 ? ` · ${ws.pending} waiting for approval` : ''}
          </p>
          <p className="flex items-center gap-1.5 text-[12px] mt-1" style={{ color: 'var(--color-text-tertiary)' }}>
            <KeyRound size={11} /> Keys kept in {ws.keys_kept_in}
          </p>
        </div>
        <div className="flex gap-2 flex-wrap">
          {!ws.active && (
            <button type="button" className="jos-btn jos-btn-primary" onClick={() => void switchTo(ws.id).then(() => reloadPrompts()).catch((e) => toast.error(errorText(e)))}>
              Work here
            </button>
          )}
          {!renaming && canRename && (
            <button type="button" className="jos-btn" onClick={() => setRenaming(true)}><Pencil size={14} /> Rename</button>
          )}
          {!personal && !confirming && canDelete && (
            <button type="button" className="jos-btn" onClick={() => setConfirming(true)}><Trash2 size={14} /> Delete</button>
          )}
        </div>
      </div>
      {confirming && (
        <div className="mt-4 flex flex-wrap items-center gap-3 p-3 rounded-xl text-[14px]" style={{ border: '1px solid var(--color-error)', color: 'var(--color-text)' }}>
          <span className="flex-1 min-w-[240px]">Delete {ws.name}? Its settings, approvals history and saved keys are removed from this computer. The shop itself isn’t touched.</span>
          <button type="button" className="jos-btn" onClick={() => setConfirming(false)}>Keep it</button>
          <button type="button" className="jos-btn" style={{ color: 'var(--color-error)', borderColor: 'var(--color-error)' }} onClick={() => void remove()}>
            <Trash2 size={14} /> Delete
          </button>
        </div>
      )}
    </div>
  );
}

export function WorkspacesPage() {
  const [params, setParams] = useSearchParams();
  const workspaces = useModules((s) => s.workspaces);
  const setWorkspaces = useModules((s) => s.setWorkspaces);
  const refresh = useModules((s) => s.refresh);
  const switchTo = useModules((s) => s.switchTo);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [name, setName] = useState('');
  const [adding, setAdding] = useState(params.get('new') === '1');
  const canCreate = useHosted((s) => s.phase !== 'signed-in' || !!s.me?.owner);
  const [templates, setTemplates] = useState<WorkspaceTemplate[]>([]);
  const [template, setTemplate] = useState('general');

  useEffect(() => {
    if (!adding || templates.length) return;
    workforceApi.templates().then((r) => setTemplates(r.templates)).catch(() => {});
  }, [adding, templates.length]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (params.get('new') === '1') setAdding(true);
  }, [params]);

  const create = async () => {
    try {
      const r = await modulesApi.createWorkspace(name.trim(), template === 'general' ? '' : template);
      setWorkspaces(r.workspaces, r.active);
      setName('');
      setAdding(false);
      setParams({});
      await switchTo(r.created.id);
      void reloadPrompts();
      toast.success(
        template === 'general'
          ? `${r.created.name} is ready. Switch on its modules next.`
          : `${r.created.name} is ready, with its modules on. Connect them on Integrations.`,
      );
      setTemplate('general');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  return (
    <Page
      label="Settings"
      title="Workspaces"
      intro="Keep your private life and each business apart, in this one install. Each workspace has its own modules, keys, approvals and history. ALFRED works in one at a time and only uses that one’s tools; briefings, alerts and approvals still gather from all of them."
      actions={!adding && canCreate ? <button type="button" className="jos-btn jos-btn-primary" onClick={() => setAdding(true)}><Plus size={15} /> New business</button> : undefined}
    >
      {adding && (
        <form className="jos-panel mt-6 p-5" onSubmit={(e) => { e.preventDefault(); void create(); }}>
          <div className="flex flex-wrap items-end gap-3">
            <label className="grid gap-1.5 text-[14px] flex-1 min-w-[240px]" style={{ color: 'var(--color-text-secondary)' }}>
              Business name
              <input className="jos-input h-10" maxLength={40} placeholder="e.g. My dropshipping store" value={name} onChange={(e) => setName(e.target.value)} autoFocus />
            </label>
            <button type="submit" className="jos-btn jos-btn-primary" disabled={!name.trim()}>Create</button>
            <button type="button" className="jos-btn" onClick={() => { setAdding(false); setParams({}); }}>Cancel</button>
          </div>
          {templates.length > 0 && (
            <fieldset className="mt-5">
              <legend className="text-[14px] mb-2" style={{ color: 'var(--color-text-secondary)' }}>What kind of business? This only switches modules on and gives each department a starting note. Change anything later.</legend>
              <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Kind of business">
                {templates.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    role="radio"
                    aria-checked={template === t.id}
                    className="text-left px-4 py-3 rounded-xl cursor-pointer"
                    style={{ border: `1px solid ${template === t.id ? 'var(--color-accent)' : 'var(--color-border)'}`, background: template === t.id ? 'var(--color-accent-subtle, transparent)' : 'transparent' }}
                    onClick={() => setTemplate(t.id)}
                  >
                    <span className="block text-[14px] font-medium" style={{ color: 'var(--color-text)' }}>{t.name}</span>
                    <span className="block text-[13px] mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>{t.summary}</span>
                  </button>
                ))}
              </div>
            </fieldset>
          )}
        </form>
      )}
      <div className="mt-6 grid gap-3">
        {workspaces.map((w) => <WorkspaceRow key={w.id} ws={w} onChanged={(ws, a) => { setWorkspaces(ws, a); void refresh(); }} />)}
      </div>
    </Page>
  );
}
