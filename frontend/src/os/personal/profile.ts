// jarvis-os: who owns this install, and the assistant's name.
import { create } from 'zustand';
import { personalApi, type AssistantSettings, type Profile } from './api';

export type ProfilePhase = 'loading' | 'offline' | 'setup' | 'ready';

interface ProfileState {
  phase: ProfilePhase;
  error: string | null;
  profile: Profile | null;
  assistantName: string;
  boot: () => Promise<void>;
  setName: (name: string) => Promise<void>;
  settingsSaved: (settings: AssistantSettings) => void;
  /** Use the app anyway (e.g. the server predates this module). */
  skip: () => void;
}

export const useProfile = create<ProfileState>((set) => ({
  phase: 'loading',
  error: null,
  profile: null,
  assistantName: 'Jarvis',

  boot: async () => {
    set({ phase: 'loading', error: null });
    try {
      const status = await personalApi.status();
      if (!status.initialized) {
        set({ phase: 'setup' });
        return;
      }
      set({ profile: status.profile, phase: 'ready' });
      personalApi
        .settings()
        .then((r) => set({ assistantName: r.settings.personality.assistant_name }))
        .catch(() => {});
    } catch (e) {
      set({ phase: 'offline', error: e instanceof Error ? e.message : String(e) });
    }
  },

  setName: async (name) => {
    const profile = await personalApi.setName(name);
    set({ profile, phase: 'ready' });
  },

  settingsSaved: (settings) => set({ assistantName: settings.personality.assistant_name }),

  skip: () => set({ phase: 'ready' }),
}));
