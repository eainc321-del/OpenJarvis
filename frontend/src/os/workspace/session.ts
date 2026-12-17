// jarvis-os: who is using this device and which workspace is open.
import { create } from 'zustand';
import { setConversationScope } from '../../lib/store';
import {
  platformApi,
  PlatformApiError,
  type PlatformStatus,
  type PlatformUser,
  type Profile,
  type WorkspaceInfo,
} from './platform-api';

const PROFILE_KEY = 'jarvis-os-profile';
const workspaceKey = (userId: string) => `jarvis-os-workspace:${userId}`;

export type SessionPhase =
  | 'loading' // talking to the server
  | 'offline' // server not reachable
  | 'setup' // first run: no people yet
  | 'choose-profile' // people exist, none chosen on this device
  | 'ready';

interface SessionState {
  phase: SessionPhase;
  error: string | null;
  status: PlatformStatus | null;
  profiles: Profile[];
  user: PlatformUser | null;
  workspaces: WorkspaceInfo[];
  workspaceId: string | null;

  boot: () => Promise<void>;
  chooseProfile: (userId: string) => Promise<void>;
  signOutProfile: () => Promise<void>;
  selectWorkspace: (workspaceId: string) => void;
  refreshWorkspaces: () => Promise<void>;
  /** Use the app without accounts (e.g. the server predates workspaces). */
  continueWithoutWorkspaces: () => void;
  completeSetup: (body: {
    owner_name: string;
    workspace_name: string;
    workspace_kind: string;
  }) => Promise<void>;
}

function pickWorkspace(userId: string, workspaces: WorkspaceInfo[]): string | null {
  const saved = localStorage.getItem(workspaceKey(userId));
  if (saved && workspaces.some((w) => w.id === saved)) return saved;
  return workspaces[0]?.id ?? null;
}

export const useSession = create<SessionState>((set, get) => {
  const enter = async (userId: string) => {
    const me = await platformApi.me(userId);
    localStorage.setItem(PROFILE_KEY, userId);
    const workspaceId = pickWorkspace(userId, me.workspaces);
    setConversationScope(workspaceId ? `${userId}:${workspaceId}` : `${userId}:none`);
    set({ user: me.user, workspaces: me.workspaces, workspaceId, phase: 'ready', error: null });
  };

  return {
    phase: 'loading',
    error: null,
    status: null,
    profiles: [],
    user: null,
    workspaces: [],
    workspaceId: null,

    boot: async () => {
      set({ phase: 'loading', error: null });
      let status: PlatformStatus;
      try {
        status = await platformApi.status();
      } catch (e) {
        set({ phase: 'offline', error: e instanceof Error ? e.message : String(e) });
        return;
      }
      set({ status });
      if (!status.initialized) {
        set({ phase: 'setup' });
        return;
      }
      const { profiles } = await platformApi.profiles();
      set({ profiles });
      const saved = localStorage.getItem(PROFILE_KEY);
      if (saved && profiles.some((p) => p.id === saved)) {
        try {
          await enter(saved);
          return;
        } catch (e) {
          if (!(e instanceof PlatformApiError && e.status === 401)) throw e;
        }
      }
      localStorage.removeItem(PROFILE_KEY);
      set({ phase: 'choose-profile' });
    },

    chooseProfile: async (userId) => {
      await enter(userId);
    },

    signOutProfile: async () => {
      localStorage.removeItem(PROFILE_KEY);
      setConversationScope('signed-out');
      const { profiles } = await platformApi.profiles();
      set({ user: null, workspaces: [], workspaceId: null, profiles, phase: 'choose-profile' });
    },

    selectWorkspace: (workspaceId) => {
      const { user, workspaces } = get();
      if (!user || !workspaces.some((w) => w.id === workspaceId)) return;
      localStorage.setItem(workspaceKey(user.id), workspaceId);
      setConversationScope(`${user.id}:${workspaceId}`);
      set({ workspaceId });
    },

    refreshWorkspaces: async () => {
      const { user, workspaceId } = get();
      if (!user) return;
      const me = await platformApi.me(user.id);
      const still = me.workspaces.some((w) => w.id === workspaceId);
      const next = still ? workspaceId : pickWorkspace(user.id, me.workspaces);
      if (next !== workspaceId) {
        setConversationScope(next ? `${user.id}:${next}` : `${user.id}:none`);
      }
      set({ user: me.user, workspaces: me.workspaces, workspaceId: next });
    },

    continueWithoutWorkspaces: () => {
      setConversationScope(null);
      set({ phase: 'ready', user: null, workspaces: [], workspaceId: null });
    },

    completeSetup: async (body) => {
      const { user, workspace } = await platformApi.bootstrap(body);
      localStorage.setItem(workspaceKey(user.id), workspace.id);
      const { profiles } = await platformApi.profiles();
      set({ profiles });
      await enter(user.id);
    },
  };
});

export const useCurrentWorkspace = (): WorkspaceInfo | null =>
  useSession((s) => s.workspaces.find((w) => w.id === s.workspaceId) ?? null);
