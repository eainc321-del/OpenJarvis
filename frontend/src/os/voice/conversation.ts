// jarvis-os: hands-free voice conversation.
//
// listen → transcribe → send to chat → speak the reply → listen again, until
// the person ends it or stays quiet. The intelligence core follows along.

import { create } from 'zustand';
import { transcribeAudio } from '../../lib/api';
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
  error: string | null;
  start: () => Promise<void>;
  stop: (reason?: string) => void;
  /** Stop talking (or listening) and listen to the person again. */
  interrupt: () => void;
}

let session: AbortController | null = null;
let turn: AbortController | null = null;
let speaker: Speaker | null = null;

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
        set({ heard: text, error: null });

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
    error: null,

    start: async () => {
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
      void loop(signal);
    },

    stop: (reason) => {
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
