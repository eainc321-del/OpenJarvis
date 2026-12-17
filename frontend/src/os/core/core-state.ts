import { create } from 'zustand';

/** What the assistant is doing, as the intelligence core shows it. */
export type CoreState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'approval' | 'error';

export const CORE_STATES: { id: CoreState; label: string; hint: string }[] = [
  { id: 'idle', label: 'Idle', hint: 'Standing by' },
  { id: 'listening', label: 'Listening', hint: 'Listening' },
  { id: 'thinking', label: 'Thinking', hint: 'Working on it' },
  { id: 'speaking', label: 'Speaking', hint: 'Responding' },
  { id: 'approval', label: 'Approval', hint: 'Waiting for your approval' },
  { id: 'error', label: 'Error', hint: 'Something needs attention' },
];

interface CoreStore {
  /** State reported by the running system (chat streaming, approvals, …). */
  live: CoreState;
  /** Manual override used for design review; null follows `live`. */
  preview: CoreState | null;
  setLive: (s: CoreState) => void;
  setPreview: (s: CoreState | null) => void;
  /**
   * Who owns `live`. While a voice conversation runs it reports listening /
   * speaking itself, so the shell's chat-streaming signal must not overwrite it.
   */
  owner: 'shell' | 'voice';
  setOwner: (o: 'shell' | 'voice') => void;
}

export const useCoreStore = create<CoreStore>((set) => ({
  live: 'idle',
  preview: null,
  setLive: (live) => set({ live }),
  setPreview: (preview) => set({ preview }),
  owner: 'shell',
  setOwner: (owner) => set({ owner }),
}));

/**
 * Live audio level, 0–1, from the microphone while listening or the voice
 * while speaking. Kept outside React state: the core reads it every frame.
 */
export const coreAudio = { level: 0, active: false };

export const useCoreState = (): CoreState =>
  useCoreStore((s) => s.preview ?? s.live);
