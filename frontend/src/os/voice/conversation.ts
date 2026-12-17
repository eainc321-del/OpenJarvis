// jarvis-os: hands-free voice conversation.
//
// listen → transcribe → send to chat → speak the reply → listen again, until
// the person ends it or stays quiet. The intelligence core follows along.

import { create } from 'zustand';
import { apiFetch, transcribeAudio } from '../../lib/api';
import { useProfile } from '../personal/profile';
import { personalCall } from '../personal/api';
import { useAppStore } from '../../lib/store';
import { coreAudio, useCoreStore, type CoreState } from '../core/core-state';
import { hasChatSender, sendChat, setSpokenReplies } from './bridge';
import { closeMic, listenForTurn, openMic } from './mic';
import { Speaker } from './speaker';
import { takeSentences, toSpeakable } from './text';

export type VoicePhase =
  | 'off'
  | 'starting'
  | 'listening'
  | 'hearing'
  | 'transcribing'
  | 'thinking'
  | 'speaking';

export const PHASE_TEXT: Record<VoicePhase, string> = {
  off: 'Voice off',
  starting: 'Starting…',
  listening: 'Listening — go ahead',
  hearing: 'Listening…',
  transcribing: 'Got it…',
  thinking: 'Thinking…',
  speaking: 'Speaking — tap to interrupt',
};

const CORE: Record<VoicePhase, CoreState> = {
  off: 'idle',
  starting: 'idle',
  listening: 'listening',
  hearing: 'listening',
  transcribing: 'thinking',
  thinking: 'thinking',
  speaking: 'speaking',
};

// Whisper's usual output for silence or noise.
const NOISE = /^[\s.,!?-]*$|^\[?(blank_audio|silence|music|noise|inaudible)\]?$|^(thank you\.?|thanks for watching!?|you)$/i;

interface VoiceState {
  phase: VoicePhase;
  heard: string;
  /** The greeting, while it is the last thing said. */
  said: string;
  error: string | null;
  /** `greet` says hello first (used when woken by "Hey Alfred"). */
  start: (opts?: { greet?: boolean }) => Promise<void>;
  stop: (reason?: string) => void;
  /** Stop talking (or listening) and listen to the person again. */
  interrupt: () => void;
}

let session: AbortController | null = null;
let turn: AbortController | null = null;
let speaker: Speaker | null = null;
let busyTimer = 0;

/** Tell the "Hey Alfred" listener to stand aside while we talk. */
function reportBusy(busy: boolean): void {
  const send = () => void apiFetch('/v1/personal/wake/busy', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ busy }),
  }).catch(() => {});
  window.clearInterval(busyTimer);
  send();
  if (busy) busyTimer = window.setInterval(send, 60000);
}

/** "Good evening, sir. What can I do for you?" — or the owner's own greeting. */
export function greetingText(now = new Date()): string {
  const { greeting, addressAs, profile } = useProfile.getState();
  if (greeting.trim()) return greeting.trim();
  const h = now.getHours();
  const part = h < 5 ? 'evening' : h < 12 ? 'morning' : h < 18 ? 'afternoon' : 'evening';
  const who = addressAs.trim() || profile?.display_name.split(/\s+/)[0] || '';
  return `Good ${part}${who ? `, ${who}` : ''}. What can I do for you?`;
}

const BRIEFED_KEY = 'jos-briefed-on';

/**
 * The first time Alfred is woken each day, he follows the greeting with a
 * short briefing from the modules that are on (e.g. the store). Empty when
 * there is nothing to say, it was already given today, or it takes too long.
 */
export async function todaysBriefing(now = new Date(), waitMs = 5000): Promise<string> {
  const day = now.toDateString();
  try {
    if (localStorage.getItem(BRIEFED_KEY) === day) return '';
  } catch {
    /* storage blocked: brief every time */
  }
  const timeout = new Promise<string>((resolve) => window.setTimeout(() => resolve(''), waitMs));
  const fetchIt = personalCall<{ text: string }>('/briefing')
    .then((r) => r.text.trim())
    .catch(() => '');
  const text = await Promise.race([fetchIt, timeout]);
  if (text) {
    try {
      localStorage.setItem(BRIEFED_KEY, day);
    } catch {
      /* ignore */
    }
  }
  return text;
}

export const useVoice = create<VoiceState>((set, get) => {
  const phase = (p: VoicePhase) => {
    set({ phase: p });
    useCoreStore.getState().setLive(CORE[p]);
    coreAudio.active = p === 'listening' || p === 'hearing' || p === 'speaking';
    if (!coreAudio.active) coreAudio.level = 0;
  };

  const level = (l: number) => {
    coreAudio.level = l;
  };

  async function speakReply(signal: AbortSignal): Promise<void> {
    const app = useAppStore;
    // Wait for the chat to start answering.
    const began = await new Promise<boolean>((resolve) => {
      if (app.getState().streamState.isStreaming) return resolve(true);
      const timeout = window.setTimeout(() => {
        unsub();
        resolve(false);
      }, 4000);
      const unsub = app.subscribe((s) => {
        if (s.streamState.isStreaming) {
          window.clearTimeout(timeout);
          unsub();
          resolve(true);
        }
      });
    });
    if (!began || signal.aborted) {
      if (!began) throw new Error('The chat did not start. Check that a model is selected.');
      return;
    }

    const voice = new Speaker({
      onLevel: level,
      onStart: () => !signal.aborted && phase('speaking'),
      onError: (e) => set({ error: `Voice: ${e.message}` }),
    });
    speaker = voice;
    let consumed = 0;
    let first = true;
    const feed = (raw: string, final: boolean) => {
      const text = toSpeakable(raw);
      // Rewriting (e.g. a code block closing) can shorten the text.
      if (text.length < consumed) consumed = text.length;
      const { done, used } = takeSentences(text.slice(consumed), final, first);
      consumed += used;
      for (const sentence of done) {
        voice.say(sentence);
        first = false;
      }
    };

    await new Promise<void>((resolve) => {
      const onAbort = () => {
        unsub();
        resolve();
      };
      signal.addEventListener('abort', onAbort, { once: true });
      const unsub = app.subscribe((s, prev) => {
        if (s.streamState.content !== prev.streamState.content && s.streamState.isStreaming) {
          feed(s.streamState.content, false);
        }
        if (!s.streamState.isStreaming) {
          unsub();
          signal.removeEventListener('abort', onAbort);
          const last = [...s.messages].reverse().find((m) => m.role === 'assistant');
          feed(last?.content || s.streamState.content, true);
          resolve();
        }
      });
      feed(app.getState().streamState.content, false);
    });
    voice.end();
    await voice.finished();
    if (speaker === voice) speaker = null;
  }

  /** Say hello before listening. */
  async function greet(signal: AbortSignal): Promise<void> {
    const text = greetingText();
    const news = todaysBriefing();
    set({ heard: '', said: text });
    const voice = new Speaker({ onLevel: level, onStart: () => !signal.aborted && phase('speaking') });
    speaker = voice;
    // "Good morning, sir." [briefing] "What can I do for you?"
    const ask = ' What can I do for you?';
    const hello = text.endsWith(ask) ? text.slice(0, -ask.length) : text;
    voice.say(hello);
    const briefing = await news;
    if (briefing && !signal.aborted) {
      voice.say(briefing);
      if (hello !== text) voice.say(ask.trim());
      set({ said: `${hello} ${briefing}${hello !== text ? ask : ''}` });
    } else if (hello !== text) {
      voice.say(ask.trim());
    }
    voice.end();
    await voice.finished();
    if (speaker === voice) speaker = null;
  }

  async function loop(signal: AbortSignal): Promise<void> {
    let quietTurns = 0;
    while (!signal.aborted) {
      turn = new AbortController();
      const t = turn.signal;
      const stopTurn = () => turn?.abort();
      signal.addEventListener('abort', stopTurn, { once: true });
      try {
        phase('listening');
        const heard = await listenForTurn({
          signal: t,
          onLevel: level,
          onSpeech: () => phase('hearing'),
        });
        if (signal.aborted) return;
        if (t.aborted) continue; // interrupted: listen again
        if (!heard) {
          get().stop('Voice ended after a quiet spell.');
          return;
        }

        phase('transcribing');
        const result = await transcribeAudio(heard.audio, heard.filename);
        if (signal.aborted) return;
        const text = (result.text || '').trim();
        if (NOISE.test(text)) {
          if (++quietTurns >= 3) get().stop("I couldn't make that out, so I've stopped listening.");
          continue;
        }
        quietTurns = 0;
        set({ heard: text, said: '', error: null });

        if (useAppStore.getState().streamState.isStreaming) {
          set({ error: 'Still answering the last message.' });
          continue;
        }
        if (!sendChat(text)) throw new Error('Open a chat to talk.');
        phase('thinking');
        await speakReply(t);
      } catch (e) {
        if (signal.aborted) return;
        if (t.aborted) continue;
        get().stop(e instanceof Error ? e.message : String(e));
        return;
      } finally {
        signal.removeEventListener('abort', stopTurn);
      }
    }
  }

  return {
    phase: 'off',
    heard: '',
    said: '',
    error: null,

    start: async (opts = {}) => {
      if (session) return;
      // Straight after opening, the model list may still be loading.
      for (let i = 0; i < 50 && !useAppStore.getState().selectedModel; i++) {
        await new Promise((r) => setTimeout(r, 100));
      }
      if (session) return;
      if (!useAppStore.getState().selectedModel) {
        set({ error: 'Pick a model first (⌘K), then try again.' });
        return;
      }
      session = new AbortController();
      const signal = session.signal;
      set({ error: null, heard: '' });
      useCoreStore.getState().setOwner('voice');
      setSpokenReplies(true);
      phase('starting');
      try {
        await openMic();
      } catch (e) {
        const denied = e instanceof DOMException && e.name === 'NotAllowedError';
        get().stop(
          denied
            ? 'Microphone access was blocked. Allow it in the browser’s address bar, then try again.'
            : e instanceof Error
              ? e.message
              : String(e),
        );
        return;
      }
      if (!hasChatSender()) {
        get().stop('Open a chat to talk.');
        return;
      }
      reportBusy(true);
      if (opts.greet) await greet(signal);
      if (!signal.aborted) void loop(signal);
    },

    stop: (reason) => {
      if (session) reportBusy(false);
      session?.abort();
      session = null;
      turn?.abort();
      speaker?.stop();
      speaker = null;
      closeMic();
      setSpokenReplies(false);
      phase('off');
      useCoreStore.getState().setOwner('shell');
      const s = useAppStore.getState().streamState;
      useCoreStore.getState().setLive(s.isStreaming ? 'thinking' : 'idle');
      set({ error: reason ?? null });
    },

    interrupt: () => {
      if (!session) return;
      speaker?.stop();
      speaker = null;
      turn?.abort();
    },
  };
});
