// jarvis-os: the active workspace, its modules, and what waits for the owner.
import { create } from 'zustand';
import { modulesApi, type ModuleEntry, type Workspace } from './api';

interface ModulesState {
  modules: ModuleEntry[];
  pending: number;
  unread: number;
  workspaces: Workspace[];
  active: string;
  loaded: boolean;
  /** Bumped on every workspace switch so pages reload their data. */
  generation: number;
  refresh: () => Promise<void>;
  setModules: (m: ModuleEntry[]) => void;
  setPending: (n: number) => void;
  setUnread: (n: number) => void;
  setWorkspaces: (w: Workspace[], active: string) => void;
  switchTo: (id: string) => Promise<void>;
}

export const useModules = create<ModulesState>((set, get) => ({
  modules: [],
  pending: 0,
  unread: 0,
  workspaces: [],
  active: '',
  loaded: false,
  generation: 0,
  refresh: async () => {
    try {
      const [m, a] = await Promise.all([modulesApi.list(), modulesApi.approvals()]);
      set({ modules: m.modules, pending: a.pending, loaded: true });
    } catch {
      // An older server without modules: the app works without them.
      set({ loaded: true });
      return;
    }
    // Newer servers only; each is optional.
    try {
      const w = await modulesApi.workspaces();
      const changed = get().active !== '' && get().active !== w.active;
      set((s) => ({ workspaces: w.workspaces, active: w.active, generation: changed ? s.generation + 1 : s.generation }));
    } catch {
      /* no workspaces on this server */
    }
    try {
      set({ unread: (await modulesApi.notifications()).unread });
    } catch {
      /* no notification centre on this server */
    }
  },
  setModules: (modules) => set({ modules }),
  setPending: (pending) => set({ pending }),
  setUnread: (unread) => set({ unread }),
  setWorkspaces: (workspaces, active) => set({ workspaces, active }),
  switchTo: async (id) => {
    const w = await modulesApi.switchWorkspace(id);
    set((s) => ({ workspaces: w.workspaces, active: w.active, generation: s.generation + 1 }));
    await get().refresh();
  },
}));

export const isOn = (modules: ModuleEntry[], id: string) => modules.some((m) => m.id === id && m.enabled);

export const activeWorkspace = (s: { workspaces: Workspace[]; active: string }): Workspace | undefined =>
  s.workspaces.find((w) => w.id === s.active);
