import { create } from 'zustand';

/** What the assistant is doing, as the intelligence core shows it. */
export type CoreState =
  | 'idle'
  | 'listening'
  | 'thinking'
  | 'researching'
  | 'executing'
  | 'speaking'
  | 'approval'
  | 'done'
  | 'error'
  | 'offline';

export const CORE_STATES: { id: CoreState; label: string; hint: string }[] = [
  { id: 'idle', label: 'Idle', hint: 'Standing by' },
  { id: 'listening', label: 'Listening', hint: 'Listening' },
  { id: 'thinking', label: 'Thinking', hint: 'Working on it' },
  { id: 'researching', label: 'Researching', hint: 'Looking things up' },
  { id: 'executing', label: 'Executing', hint: 'Using a tool' },
  { id: 'speaking', label: 'Speaking', hint: 'Responding' },
  { id: 'approval', label: 'Approval', hint: 'Waiting for your approval' },
  { id: 'done', label: 'Done', hint: 'Done' },
  { id: 'error', label: 'Error', hint: 'Something needs attention' },
  { id: 'offline', label: 'Offline', hint: 'Server not reachable' },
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

/** Tools that look things up, as opposed to ones that change or prepare things. */
const RESEARCH_TOOL = /research|search|watchlist|lookup|quote|news|web|read|list|overview|sales|products|briefing|status/i;

/** What the core shows while a reply is streaming, from the tools in use. */
export function streamingState(tools: { tool: string; status: string }[]): CoreState {
  const running = tools.filter((t) => t.status === 'running');
  if (running.length === 0) return 'thinking';
  return running.some((t) => !RESEARCH_TOOL.test(t.tool)) ? 'executing' : 'researching';
}
