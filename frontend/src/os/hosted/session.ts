// jarvis-os: a shared hosted ALFRED (ADR 0021) — who is signed in, their
// workspaces and roles. On the owner's own PC there is no sign-in at all.
import { create } from 'zustand';
import { apiFetch } from '../../lib/api';

export type Role = 'owner' | 'admin' | 'operator' | 'viewer' | 'auditor';

export interface Me {
  hosted: true;
  email: string;
  owner: boolean;
  active: string;
  role: Role;
  roles: Record<Role, string>;
  workspaces: { id: string; name: string; role: Role }[];
}

export interface Member {
  email: string;
  role: Role;
  fixed: boolean;
}

export interface MemberList {
  workspace: string;
  members: Member[];
  can_manage: boolean;
  can_add_admins: boolean;
}

export interface AuditEntry {
  at: number;
  email: string;
  workspace?: string;
  method?: string;
  path?: string;
  status?: number;
  event?: string;
}

async function auth<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await apiFetch(`/auth${path}`, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data: any = null;
  try {
    data = await res.json();
  } catch {
    /* empty */
  }
  if (!res.ok) {
    const err = new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${res.status})`);
    (err as Error & { status?: number }).status = res.status;
    throw err;
  }
  return data as T;
}

export const authApi = {
  config: () => auth<{ hosted: boolean; provider?: string }>('/config'),
  me: () => auth<Me>('/me'),
  logout: () => auth<{ ok: boolean }>('/logout', 'POST'),
  members: (ws: string) => auth<MemberList>(`/members/${encodeURIComponent(ws)}`),
  setMember: (ws: string, email: string, role: Role) => auth<MemberList>(`/members/${encodeURIComponent(ws)}`, 'PUT', { email, role }),
  removeMember: (ws: string, email: string) => auth<MemberList>(`/members/${encodeURIComponent(ws)}/remove`, 'POST', { email }),
  audit: (limit = 200) => auth<{ entries: AuditEntry[] }>(`/audit?limit=${limit}`),
};

/** Where to send the browser to sign in, coming back to this page. */
export function loginUrl(path: string): string {
  const next = path.startsWith('/') && !path.startsWith('//') ? path : '/';
  return `/auth/login?next=${encodeURIComponent(next)}`;
}

type Phase = 'checking' | 'local' | 'signed-in' | 'signed-out';

interface HostedState {
  phase: Phase;
  provider: string;
  me: Me | null;
  error: string;
  load: () => Promise<void>;
  signOut: () => Promise<void>;
}

export const useHosted = create<HostedState>((set) => ({
  phase: 'checking',
  provider: '',
  me: null,
  error: '',
  load: async () => {
    let cfg: { hosted: boolean; provider?: string };
    try {
      cfg = await authApi.config();
    } catch {
      // An older server, or none at all: the usual start-up screens decide.
      set({ phase: 'local' });
      return;
    }
    if (!cfg.hosted) {
      set({ phase: 'local' });
      return;
    }
    try {
      set({ phase: 'signed-in', provider: cfg.provider ?? '', me: await authApi.me(), error: '' });
    } catch (e) {
      set({ phase: 'signed-out', provider: cfg.provider ?? '', me: null, error: (e as { status?: number }).status === 401 ? '' : String((e as Error).message ?? e) });
    }
  },
  signOut: async () => {
    try {
      await authApi.logout();
    } finally {
      set({ phase: 'signed-out', me: null });
    }
  },
}));
