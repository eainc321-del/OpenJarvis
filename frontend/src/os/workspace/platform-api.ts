// jarvis-os: client for the accounts & workspaces API (/v1/platform).
import { apiFetch } from '../../lib/api';

export const USER_HEADER = 'X-Jarvis-User';

export type Role = 'owner' | 'admin' | 'operator' | 'viewer' | 'auditor';

export interface PlatformStatus {
  initialized: boolean;
  auth_mode: string;
  roles: Role[];
  workspace_kinds: { id: string; label: string }[];
  accents: string[];
}

export interface Profile {
  id: string;
  display_name: string;
  avatar_color: string;
}

export interface PlatformUser extends Profile {
  email: string;
  is_admin: boolean;
  created_at: number;
}

export interface WorkspaceInfo {
  id: string;
  name: string;
  kind: string;
  kind_label: string;
  accent: string;
  description: string;
  archived: boolean;
  created_at: number;
  role?: Role;
}

export interface Member extends PlatformUser {
  role: Role;
  joined_at: number;
}

export interface AssistantSettings {
  personality: {
    assistant_name: string;
    address_user_as: string;
    formality: 'formal' | 'balanced' | 'casual';
    humor: 'none' | 'dry' | 'playful';
    verbosity: 'brief' | 'balanced' | 'detailed';
    notes: string;
  };
  voice: {
    enabled: boolean;
    stt_backend: 'auto' | 'faster-whisper' | 'openai' | 'deepgram';
    tts_backend: 'auto' | 'kokoro' | 'openai_tts' | 'cartesia' | 'elevenlabs';
    voice_id: string;
    speed: number;
    wake_word: boolean;
  };
  ai: {
    provider: 'auto' | 'local' | 'anthropic' | 'openai' | 'google' | 'openrouter';
    default_model: string;
    allow_cloud: boolean;
    monthly_budget_usd: number | null;
  };
  privacy: {
    data_retention: 'standard' | 'zero_retention_providers' | 'local_only';
    share_memory_across_workspaces: boolean;
  };
}

export interface SettingsResponse {
  settings: AssistantSettings;
  can_edit: boolean;
  applied: boolean;
}

export class PlatformApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function call<T>(
  path: string,
  opts: { method?: string; body?: unknown; user?: string | null } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  if (opts.user) headers[USER_HEADER] = opts.user;
  const res = await apiFetch(`/v1/platform${path}`, {
    method: opts.method ?? 'GET',
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  let data: any = null;
  try {
    data = await res.json();
  } catch {
    /* empty body */
  }
  if (!res.ok) {
    const detail = data?.detail;
    const message = typeof detail === 'string'
      ? detail
      : Array.isArray(detail)
        ? detail.map((d: any) => d?.msg).filter(Boolean).join('; ')
        : `Request failed (${res.status})`;
    throw new PlatformApiError(message, res.status);
  }
  return data as T;
}

export const platformApi = {
  status: () => call<PlatformStatus>('/status'),
  bootstrap: (body: {
    owner_name: string;
    owner_email?: string;
    workspace_name: string;
    workspace_kind: string;
  }) => call<{ user: PlatformUser; workspace: WorkspaceInfo }>('/bootstrap', { method: 'POST', body }),
  profiles: () => call<{ profiles: Profile[] }>('/profiles'),
  me: (user: string) =>
    call<{ user: PlatformUser; workspaces: WorkspaceInfo[] }>('/me', { user }),
  users: (user: string) => call<{ users: PlatformUser[] }>('/users', { user }),
  createUser: (user: string, body: { display_name: string; email?: string; is_admin?: boolean }) =>
    call<PlatformUser>('/users', { method: 'POST', body, user }),
  workspaces: (user: string, includeArchived = false) =>
    call<{ workspaces: WorkspaceInfo[] }>(
      `/workspaces${includeArchived ? '?include_archived=true' : ''}`,
      { user },
    ),
  createWorkspace: (
    user: string,
    body: { name: string; kind: string; description?: string; owner_id?: string },
  ) => call<WorkspaceInfo>('/workspaces', { method: 'POST', body, user }),
  updateWorkspace: (
    user: string,
    id: string,
    body: Partial<Pick<WorkspaceInfo, 'name' | 'description' | 'accent' | 'archived'>>,
  ) => call<WorkspaceInfo>(`/workspaces/${encodeURIComponent(id)}`, { method: 'PATCH', body, user }),
  members: (user: string, id: string) =>
    call<{ members: Member[] }>(`/workspaces/${encodeURIComponent(id)}/members`, { user }),
  addMember: (user: string, id: string, body: { user_id: string; role: Role }) =>
    call(`/workspaces/${encodeURIComponent(id)}/members`, { method: 'POST', body, user }),
  changeRole: (user: string, id: string, memberId: string, role: Role) =>
    call(`/workspaces/${encodeURIComponent(id)}/members/${encodeURIComponent(memberId)}`, {
      method: 'PATCH',
      body: { role },
      user,
    }),
  removeMember: (user: string, id: string, memberId: string) =>
    call(`/workspaces/${encodeURIComponent(id)}/members/${encodeURIComponent(memberId)}`, {
      method: 'DELETE',
      user,
    }),
  settings: (user: string, id: string) =>
    call<SettingsResponse>(`/workspaces/${encodeURIComponent(id)}/settings`, { user }),
  saveSettings: (user: string, id: string, settings: AssistantSettings) =>
    call<SettingsResponse>(`/workspaces/${encodeURIComponent(id)}/settings`, {
      method: 'PUT',
      body: settings,
      user,
    }),
};
