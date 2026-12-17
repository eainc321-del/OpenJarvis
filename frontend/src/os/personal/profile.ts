// jarvis-os: who owns this install, and the assistant's name.
import { create } from 'zustand';
import { personalApi, type AssistantSettings, type Profile } from './api';

export type ProfilePhase = 'loading' | 'offline' | 'setup' | 'ready';

interface ProfileState {
  phase: ProfilePhase;
  error: string | null;
  profile: Profile | null;
  assistantName: string;
  voiceEnabled: boolean;
  /** Custom wake-up greeting; blank means one for the time of day. */
  greeting: string;
  addressAs: string;
  /** Personality instructions for typed chat and for spoken conversation. */
  prompts: { chat: string; voice: string };
  boot: () => Promise<void>;
  setName: (name: string) => Promise<void>;
  settingsSaved: (settings: AssistantSettings) => void;
  /** Fetch the instructions again (e.g. after a module is switched on). */
  reloadPrompts: () => Promise<void>;
  /** Use the app anyway (e.g. the server predates this module). */
  skip: () => void;
}

const fromSettings = (s: AssistantSettings) => ({
  assistantName: s.personality.assistant_name,
  voiceEnabled: s.voice.enabled,
  greeting: s.voice.greeting,
  addressAs: s.personality.address_user_as,
});

async function loadPrompts(set: (p: Partial<ProfileState>) => void) {
  try {
    const [chat, voice] = await Promise.all([
      personalApi.systemPrompt(false),
      personalApi.systemPrompt(true),
    ]);
    set({ prompts: { chat: chat.prompt, voice: voice.prompt } });
  } catch {
    // An older server without personality support: chat works without it.
  }
}

export const useProfile = create<ProfileState>((set) => ({
  phase: 'loading',
  error: null,
  profile: null,
  assistantName: 'Alfred',
  greeting: '',
  addressAs: '',
  voiceEnabled: true,
  prompts: { chat: '', voice: '' },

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
        .then((r) => set(fromSettings(r.settings)))
        .catch(() => {});
      void loadPrompts(set);
    } catch (e) {
      set({ phase: 'offline', error: e instanceof Error ? e.message : String(e) });
    }
  },

  setName: async (name) => {
    const profile = await personalApi.setName(name);
    set({ profile, phase: 'ready' });
  },

  settingsSaved: (settings) => {
    set(fromSettings(settings));
    void loadPrompts(set);
  },

  reloadPrompts: () => loadPrompts(set),

  skip: () => set({ phase: 'ready' }),
}));
