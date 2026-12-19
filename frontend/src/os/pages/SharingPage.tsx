// jarvis-os: Sharing — who can use the shared business workspaces of a
// hosted ALFRED, with which role, and the audit log (ADR 0021). On the
// owner's own PC it explains what hosted mode is; nothing here turns it on.
import { useCallback, useEffect, useState } from 'react';
import { LogOut, ShieldCheck, Trash2, UserPlus } from 'lucide-react';
import { toast } from 'sonner';
import { authApi, useHosted, type AuditEntry, type MemberList, type Role } from '../hosted/session';
import { useModules } from '../modules/state';
import { Row } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';
import { ago } from './BackgroundPage';

const soft = { color: 'var(--color-text-secondary)' };
const faint = { color: 'var(--color-text-tertiary)' };

export const ROLE_NAMES: Record<Role, string> = {
  owner: 'Owner',
  admin: 'Admin',
  operator: 'Operator',
  viewer: 'Viewer',
  auditor: 'Auditor',
};

/** The roles this person may hand out in a workspace. */
export function grantable(list: Pick<MemberList, 'can_manage' | 'can_add_admins'>): Role[] {
  if (!list.can_manage) return [];
  const base: Role[] = ['operator', 'viewer', 'auditor'];
  return list.can_add_admins ? ['admin', ...base] : base;
}

/** One audit line in plain words. */
export function auditText(e: AuditEntry): string {
  if (e.event && e.event !== 'refused') return `${e.email} ${e.event}`;
  const what = `${e.method ?? ''} ${e.path?.replace('/v1/personal', '') ?? ''}`.trim();
  return `${e.email} ${e.status === 403 ? 'was refused' : 'did'} ${what}${e.status && e.status !== 403 && e.status >= 400 ? ` (error ${e.status})` : ''}`;
}

function LocalExplainer() {
  return (
    <Panel className="mt-6" title="Sharing is off on this PC">
      <div className="grid gap-3 text-[14px]" style={soft}>
        <p>
          This ALFRED is yours alone: it runs on this PC, only answers this PC, and has no sign-in. Your Personal workspace and health
          data never leave it.
        </p>
        <p>
          To work on a business together, you can run a <strong style={{ color: 'var(--color-text)' }}>second, shared ALFRED</strong> on a
          server of your own. Everyone signs in with their Google account, sees only the business workspaces you add them to, and gets a
          role: admin, operator, viewer or auditor. Every change is logged, and backups are encrypted.
        </p>
        <p>
          <strong style={{ color: 'var(--color-text)' }}>It costs money and needs your go-ahead.</strong> A small server is about $5 to $25 a
          month, and you make the Google sign-in yourself. ALFRED never rents a server or signs up for anything for you. The steps are in{' '}
          <code>deploy/hosted/README.md</code>.
        </p>
      </div>
    </Panel>
  );
}

function Members({ ws, wsName }: { ws: string; wsName: string }) {
  const [list, setList] = useState<MemberList | null>(null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('operator');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setList(await authApi.members(ws));
    } catch (e) {
      toast.error(errorText(e));
    }
  }, [ws]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = async (fn: () => Promise<MemberList>, done: string) => {
    setBusy(true);
    try {
      setList(await fn());
      toast.success(done);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  if (!list) return <Empty>Loading…</Empty>;
  const roles = grantable(list);
  return (
    <Panel className="mt-5" title={`People in ${wsName}`}>
      <ul className="grid gap-1" data-testid="members">
        {list.members.map((m) => (
          <li key={m.email} className="flex items-center gap-3 py-2" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
            <span className="flex-1 min-w-0 truncate text-[14px]" style={{ color: 'var(--color-text)' }}>{m.email}</span>
            {roles.length > 0 && !m.fixed && (m.role !== 'admin' || list.can_add_admins) ? (
              <>
                <select
                  className="jos-input !w-auto !h-8 !py-0"
                  aria-label={`Role of ${m.email}`}
                  value={m.role}
                  disabled={busy}
                  onChange={(e) => void act(() => authApi.setMember(ws, m.email, e.target.value as Role), 'Role changed.')}
                >
                  {roles.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
                </select>
                <button
                  type="button"
                  className="jos-btn !h-8"
                  disabled={busy}
                  title={`Remove ${m.email}`}
                  onClick={() => void act(() => authApi.removeMember(ws, m.email), 'Removed. If this was their last workspace, they’re signed out everywhere.')}
                >
                  <Trash2 size={13} />
                </button>
              </>
            ) : (
              <span className="text-[13px]" style={faint}>{ROLE_NAMES[m.role]}</span>
            )}
          </li>
        ))}
      </ul>
      {roles.length > 0 && (
        <form
          className="mt-4 flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void act(() => authApi.setMember(ws, email.trim(), role), 'Added. They can sign in now.').then(() => setEmail(''));
          }}
        >
          <label className="grid gap-1 text-[13px] flex-1 min-w-[220px]" style={soft}>
            Their sign-in email
            <input className="jos-input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" />
          </label>
          <select className="jos-input !w-auto" aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {roles.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
          </select>
          <button type="submit" className="jos-btn jos-btn-primary" disabled={busy || !email.includes('@')}>
            <UserPlus size={14} /> Add
          </button>
        </form>
      )}
    </Panel>
  );
}

function Audit() {
  const [entries, setEntries] = useState<AuditEntry[] | null>(null);
  useEffect(() => {
    authApi.audit(100).then((r) => setEntries(r.entries)).catch(() => setEntries([]));
  }, []);
  return (
    <Panel className="mt-5" title={<span className="flex items-center gap-2"><ShieldCheck size={15} /> Audit log</span>}>
      <p className="text-[13px] mb-2" style={faint}>Every change and every refused request. What people typed is never logged, only what they did.</p>
      {entries === null ? <Empty>Loading…</Empty> : entries.length === 0 ? <Empty>Nothing yet.</Empty> : (
        <ul className="grid gap-1.5" data-testid="audit">
          {entries.map((e, i) => (
            <li key={`${e.at}-${i}`} className="text-[13px] flex gap-3">
              <span className="shrink-0 w-24" style={faint}>{ago(e.at)}</span>
              <span style={{ color: e.status === 403 ? 'var(--color-warning)' : 'var(--color-text-secondary)' }}>{auditText(e)}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function SharingPage() {
  const phase = useHosted((s) => s.phase);
  const me = useHosted((s) => s.me);
  const signOut = useHosted((s) => s.signOut);
  const workspaces = useModules((s) => s.workspaces);
  const active = workspaces.find((w) => w.active);

  if (phase !== 'signed-in' || !me) {
    return (
      <Page label="Settings" title="Sharing" intro="Work on a business together with family, without sharing your private life.">
        <LocalExplainer />
      </Page>
    );
  }

  const mine = me.workspaces.find((w) => w.id === (active?.id ?? me.active));
  const canAudit = me.owner || me.workspaces.some((w) => w.role === 'admin' || w.role === 'auditor');
  return (
    <Page
      label="Settings"
      title="Sharing"
      intro="Who can use this shared ALFRED, and what each person may do. Each person sees only the workspaces they're in."
      actions={<button type="button" className="jos-btn" onClick={() => void signOut()}><LogOut size={14} /> Sign out</button>}
    >
      <Panel className="mt-6" title="You">
        <Row label="Signed in as">
          <span className="text-[14px]" style={{ color: 'var(--color-text)' }}>{me.email}</span>
        </Row>
        <Row label="Your workspaces">
          <ul className="grid gap-1 text-[14px]">
            {me.workspaces.map((w) => (
              <li key={w.id} style={{ color: 'var(--color-text)' }}>
                {w.name} <span style={faint}>· {ROLE_NAMES[w.role]}: {me.roles[w.role]}</span>
              </li>
            ))}
          </ul>
        </Row>
      </Panel>
      {mine && <Members key={mine.id} ws={mine.id} wsName={mine.name} />}
      {canAudit && <Audit />}
    </Page>
  );
}
