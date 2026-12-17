// jarvis-os: react when the "Hey Alfred" listener hears the wake word.
//
// The listener runs outside the browser and tells the server; the server
// passes a `wake` event to every open window over this stream. (fetch rather
// than EventSource, so the auth header is sent when the server needs one.)
import { useEffect } from 'react';
import { useNavigate } from 'react-router';
import { apiFetch } from '../../lib/api';
import { useAppStore } from '../../lib/store';
import { useVoice } from './conversation';

export function useWakeEvents(enabled: boolean): void {
  const navigate = useNavigate();

  useEffect(() => {
    if (!enabled) return;
    const stop = new AbortController();

    const onWake = () => {
      window.focus();
      const voice = useVoice.getState();
      if (voice.phase !== 'off') {
        voice.interrupt(); // already talking: just listen
        return;
      }
      if (window.location.pathname.startsWith('/chat')) {
        void voice.start({ greet: true });
      } else {
        const app = useAppStore.getState();
        app.createConversation(app.selectedModel);
        navigate('/chat?talk=1&greet=1');
      }
    };

    const listen = async () => {
      let wait = 1000;
      while (!stop.signal.aborted) {
        try {
          const res = await apiFetch('/v1/personal/wake/events', { signal: stop.signal });
          if (!res.ok || !res.body) throw new Error(`wake events: ${res.status}`);
          wait = 1000;
          const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
          let buf = '';
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            buf += value;
            let end: number;
            while ((end = buf.indexOf('\n\n')) >= 0) {
              const block = buf.slice(0, end);
              buf = buf.slice(end + 2);
              if (/^event: wake$/m.test(block)) onWake();
            }
          }
        } catch {
          if (stop.signal.aborted) return;
        }
        await new Promise((r) => setTimeout(r, wait));
        wait = Math.min(wait * 2, 30000);
      }
    };
    void listen();
    return () => stop.abort();
  }, [enabled, navigate]);
}
