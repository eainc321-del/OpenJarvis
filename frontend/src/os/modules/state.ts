// jarvis-os: which modules are on, and how many things wait for approval.
import { create } from 'zustand';
import { modulesApi, type ModuleEntry } from './api';

interface ModulesState {
  modules: ModuleEntry[];
  pending: number;
  loaded: boolean;
  refresh: () => Promise<void>;
  setModules: (m: ModuleEntry[]) => void;
  setPending: (n: number) => void;
}

export const useModules = create<ModulesState>((set) => ({
  modules: [],
  pending: 0,
  loaded: false,
  refresh: async () => {
    try {
      const [m, a] = await Promise.all([modulesApi.list(), modulesApi.approvals()]);
      set({ modules: m.modules, pending: a.pending, loaded: true });
    } catch {
      // An older server without modules: the app works without them.
      set({ loaded: true });
    }
  },
  setModules: (modules) => set({ modules }),
  setPending: (pending) => set({ pending }),
}));

export const isOn = (modules: ModuleEntry[], id: string) => modules.some((m) => m.id === id && m.enabled);
