import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Check, Plus, UserPlus, X } from 'lucide-react';
import { toast } from 'sonner';
import { Avatar } from '../shell/Avatar';
import { platformApi, type Member, type PlatformUser, type Role } from '../workspace/platform-api';
import { useCurrentWorkspace, useSession } from '../workspace/session';

const ROLE_INFO: Record<Role, string> = {
  owner: 'Full control, including archiving the workspace',
  admin: 'Manages people and assistant settings',
  operator: 'Uses the assistant and runs approved actions',
  viewer: 'Read-only access',
  auditor: 'Reads logs and approvals for review',
};
const ROLES = Object.keys(ROLE_INFO) as Role[];
const MANAGERS: (Role | undefined)[] = ['owner', 'admin'];

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

function Section({ title, description, action, children }: { title: string; description?: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="jos-panel p-6">
      <header className="flex items-start gap-4 mb-5">
        <div className="flex-1">
          <h2 className="text-[17px] font-medium" style={{ color: 'var(--color-text)' }}>{title}</h2>
          {description && <p className="text-[14px] mt-1" style={{ color: 'var(--color-text-secondary)' }}>{description}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function WorkspacesPage() {
  const user = useSession((s) => s.user);
  const workspaces = useSession((s) => s.workspaces);
  const status = useSession((s) => s.status);
  const selectWorkspace = useSession((s) => s.selectWorkspace);
  const refreshWorkspaces = useSession((s) => s.refreshWorkspaces);
  const current = useCurrentWorkspace();
  const isAdmin = !!user?.is_admin;
  const canManage = MANAGERS.includes(current?.role);

  const [people, setPeople] = useState<PlatformUser[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [newWs, setNewWs] = useState<{ name: string; kind: string; owner_id: string } | null>(null);
  const [newPerson, setNewPerson] = useState<{ display_name: string; email: string; is_admin: boolean } | null>(null);
  const [addMember, setAddMember] = useState<{ user_id: string; role: Role }>({ user_id: '', role: 'operator' });

  const loadPeople = useCallback(() => {
    if (user && isAdmin) platformApi.users(user.id).then((r) => setPeople(r.users)).catch(() => {});
  }, [user, isAdmin]);

  const loadMembers = useCallback(() => {
    if (user && current) platformApi.members(user.id, current.id).then((r) => setMembers(r.members)).catch(() => setMembers([]));
  }, [user, current]);

  useEffect(loadPeople, [loadPeople]);
  useEffect(loadMembers, [loadMembers]);

  if (!user) {
    return (
      <div className="p-10 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
        Workspaces are off for this session. Start a server with the accounts module to use them.
      </div>
    );
  }

  const run = async (fn: () => Promise<unknown>, done: string) => {
    try {
      await fn();
      toast.success(done);
      await refreshWorkspaces();
      loadMembers();
      loadPeople();
      return true;
    } catch (e) {
      toast.error(errText(e));
      return false;
    }
  };

  const nonMembers = people.filter((p) => !members.some((m) => m.id === p.id));

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[1100px] px-6 lg:px-10 py-8 flex flex-col gap-6">
        <div>
          <div className="jos-label">Workspace system</div>
          <h1 className="mt-2 text-[28px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>Workspaces & people</h1>
          <p className="mt-1.5 text-[15px] max-w-[680px]" style={{ color: 'var(--color-text-secondary)' }}>
            Each business is its own workspace. Chats, memory, connections and assistant settings never cross between
            workspaces, and people only see the ones they've been added to.
          </p>
        </div>

        <Section
          title="Workspaces"
          description={isAdmin ? 'Create a workspace for each business and choose who owns it.' : 'The businesses you have access to.'}
          action={isAdmin && !newWs && (
            <button type="button" className="jos-btn" onClick={() => setNewWs({ name: '', kind: 'general', owner_id: user.id })}>
              <Plus size={15} /> New workspace
            </button>
          )}
        >
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {workspaces.map((w) => {
              const active = w.id === current?.id;
              return (
                <button
                  key={w.id}
                  type="button"
                  onClick={() => selectWorkspace(w.id)}
                  className="text-left p-4 rounded-xl cursor-pointer transition-colors"
                  style={{
                    border: `1px solid ${active ? 'rgba(128,220,232,0.4)' : 'var(--color-border)'}`,
                    background: active ? 'rgba(128,220,232,0.06)' : 'rgba(9,13,18,0.4)',
                  }}
                >
                  <div className="flex items-center gap-3">
                    <Avatar name={w.name} color={w.accent} size={36} />
                    <div className="min-w-0 flex-1">
                      <div className="text-[15px] font-medium truncate" style={{ color: 'var(--color-text)' }}>{w.name}</div>
                      <div className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{w.kind_label}</div>
                    </div>
                    {active && <Check size={16} style={{ color: 'var(--color-accent)' }} />}
                  </div>
                  <div className="mt-3 text-[13px] capitalize" style={{ color: 'var(--color-text-secondary)' }}>{w.role}</div>
                </button>
              );
            })}
          </div>

          {newWs && (
            <form
              className="mt-5 grid gap-3 sm:grid-cols-[1fr_200px_200px_auto] items-end p-4 rounded-xl"
              style={{ border: '1px solid var(--color-border)' }}
              onSubmit={async (e) => {
                e.preventDefault();
                const ok = await run(
                  () => platformApi.createWorkspace(user.id, { name: newWs.name.trim(), kind: newWs.kind, owner_id: newWs.owner_id }),
                  'Workspace created',
                );
                if (ok) setNewWs(null);
              }}
            >
              <label className="block">
                <span className="block text-[13px] mb-1.5" style={{ color: 'var(--color-text-secondary)' }}>Name</span>
                <input className="jos-input" required maxLength={80} value={newWs.name} onChange={(e) => setNewWs({ ...newWs, name: e.target.value })} autoFocus />
              </label>
              <label className="block">
                <span className="block text-[13px] mb-1.5" style={{ color: 'var(--color-text-secondary)' }}>Type</span>
                <select className="jos-input" value={newWs.kind} onChange={(e) => setNewWs({ ...newWs, kind: e.target.value })}>
                  {status?.workspace_kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
                </select>
              </label>
              <label className="block">
                <span className="block text-[13px] mb-1.5" style={{ color: 'var(--color-text-secondary)' }}>Owner</span>
                <select className="jos-input" value={newWs.owner_id} onChange={(e) => setNewWs({ ...newWs, owner_id: e.target.value })}>
                  {people.map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
                </select>
              </label>
              <div className="flex gap-2">
                <button type="submit" className="jos-btn jos-btn-primary" disabled={!newWs.name.trim()}>Create</button>
                <button type="button" className="jos-btn" onClick={() => setNewWs(null)} aria-label="Cancel"><X size={15} /></button>
              </div>
              {newWs.kind === 'finance' || newWs.kind === 'peptides' ? (
                <p className="sm:col-span-4 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
                  Regulated business: this workspace starts with cloud AI off and data kept on this computer. You can change that in its Assistant settings.
                </p>
              ) : null}
            </form>
          )}
        </Section>

        {current && (
          <Section
            title={`People in ${current.name}`}
            description={canManage ? 'Add people and choose what they can do here.' : 'Only owners and admins can change membership.'}
          >
            <ul className="flex flex-col">
              {members.map((m) => (
                <li key={m.id} className="flex items-center gap-4 py-3" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                  <Avatar name={m.display_name} color={m.avatar_color} size={34} />
                  <div className="flex-1 min-w-0">
                    <div className="text-[15px]" style={{ color: 'var(--color-text)' }}>
                      {m.display_name}{m.id === user.id && <span style={{ color: 'var(--color-text-tertiary)' }}> (you)</span>}
                    </div>
                    <div className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{ROLE_INFO[m.role]}</div>
                  </div>
                  {canManage ? (
                    <>
                      <select
                        className="jos-input w-[140px] h-9 text-[14px]"
                        value={m.role}
                        aria-label={`Role for ${m.display_name}`}
                        onChange={(e) => run(() => platformApi.changeRole(user.id, current.id, m.id, e.target.value as Role), 'Role updated')}
                      >
                        {ROLES.map((r) => <option key={r} value={r}>{r[0]!.toUpperCase() + r.slice(1)}</option>)}
                      </select>
                      <button
                        type="button"
                        className="jos-btn h-9 px-2.5"
                        aria-label={`Remove ${m.display_name}`}
                        title="Remove from workspace"
                        onClick={() => run(() => platformApi.removeMember(user.id, current.id, m.id), 'Removed from workspace')}
                      >
                        <X size={15} />
                      </button>
                    </>
                  ) : (
                    <span className="text-[14px] capitalize" style={{ color: 'var(--color-text-secondary)' }}>{m.role}</span>
                  )}
                </li>
              ))}
            </ul>
            {canManage && isAdmin && nonMembers.length > 0 && (
              <form
                className="mt-4 flex flex-wrap items-center gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (addMember.user_id) run(() => platformApi.addMember(user.id, current.id, addMember), 'Added to workspace');
                }}
              >
                <select className="jos-input w-[220px]" value={addMember.user_id} onChange={(e) => setAddMember({ ...addMember, user_id: e.target.value })} aria-label="Person to add">
                  <option value="">Add a person…</option>
                  {nonMembers.map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
                </select>
                <select className="jos-input w-[150px]" value={addMember.role} onChange={(e) => setAddMember({ ...addMember, role: e.target.value as Role })} aria-label="Role">
                  {ROLES.map((r) => <option key={r} value={r}>{r[0]!.toUpperCase() + r.slice(1)}</option>)}
                </select>
                <button type="submit" className="jos-btn" disabled={!addMember.user_id}><UserPlus size={15} /> Add</button>
              </form>
            )}
          </Section>
        )}

        {isAdmin && (
          <Section
            title="People on this system"
            description="Everyone who can pick a profile on this device. New people see nothing until you add them to a workspace."
            action={!newPerson && (
              <button type="button" className="jos-btn" onClick={() => setNewPerson({ display_name: '', email: '', is_admin: false })}>
                <UserPlus size={15} /> Add person
              </button>
            )}
          >
            <ul className="grid gap-2 sm:grid-cols-2">
              {people.map((p) => (
                <li key={p.id} className="flex items-center gap-3 p-3 rounded-xl" style={{ border: '1px solid var(--color-border-subtle)' }}>
                  <Avatar name={p.display_name} color={p.avatar_color} size={32} />
                  <span className="flex-1 text-[15px] truncate" style={{ color: 'var(--color-text)' }}>{p.display_name}</span>
                  {p.is_admin && <span className="text-[12px] px-2 py-0.5 rounded-full" style={{ color: 'var(--color-accent)', border: '1px solid var(--color-border)' }}>Admin</span>}
                </li>
              ))}
            </ul>
            {newPerson && (
              <form
                className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto_auto] items-end p-4 rounded-xl"
                style={{ border: '1px solid var(--color-border)' }}
                onSubmit={async (e) => {
                  e.preventDefault();
                  const ok = await run(
                    () => platformApi.createUser(user.id, { ...newPerson, display_name: newPerson.display_name.trim() }),
                    'Person added',
                  );
                  if (ok) setNewPerson(null);
                }}
              >
                <label className="block">
                  <span className="block text-[13px] mb-1.5" style={{ color: 'var(--color-text-secondary)' }}>Name</span>
                  <input className="jos-input" required maxLength={60} value={newPerson.display_name} onChange={(e) => setNewPerson({ ...newPerson, display_name: e.target.value })} autoFocus />
                </label>
                <label className="block">
                  <span className="block text-[13px] mb-1.5" style={{ color: 'var(--color-text-secondary)' }}>Email (optional)</span>
                  <input className="jos-input" type="email" maxLength={200} value={newPerson.email} onChange={(e) => setNewPerson({ ...newPerson, email: e.target.value })} />
                </label>
                <label className="flex items-center gap-2 h-10 text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
                  <input type="checkbox" checked={newPerson.is_admin} onChange={(e) => setNewPerson({ ...newPerson, is_admin: e.target.checked })} />
                  Administrator
                </label>
                <div className="flex gap-2">
                  <button type="submit" className="jos-btn jos-btn-primary" disabled={!newPerson.display_name.trim()}>Add</button>
                  <button type="button" className="jos-btn" onClick={() => setNewPerson(null)} aria-label="Cancel"><X size={15} /></button>
                </div>
              </form>
            )}
          </Section>
        )}
      </div>
    </div>
  );
}
