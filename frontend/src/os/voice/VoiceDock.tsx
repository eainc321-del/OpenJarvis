// jarvis-os: start, follow and end a voice conversation from the chat screen.
import { useEffect } from 'react';
import { Mic, Square, Hand } from 'lucide-react';
import { IntelligenceCore } from '../core/IntelligenceCore';
import { useCoreState } from '../core/core-state';
import { useProfile } from '../personal/profile';
import { PHASE_TEXT, useVoice } from './conversation';

export function VoiceDock({ autoStart = false, greet = false }: { autoStart?: boolean; greet?: boolean }) {
  const phase = useVoice((s) => s.phase);
  const heard = useVoice((s) => s.heard);
  const said = useVoice((s) => s.said);
  const error = useVoice((s) => s.error);
  const start = useVoice((s) => s.start);
  const stop = useVoice((s) => s.stop);
  const interrupt = useVoice((s) => s.interrupt);
  const coreState = useCoreState();
  const assistantName = useProfile((s) => s.assistantName);
  const voiceEnabled = useProfile((s) => s.voiceEnabled);
  const on = phase !== 'off';

  // Arriving from "Talk" on the Command page.
  useEffect(() => {
    if (!autoStart) return;
    const t = window.setTimeout(() => void useVoice.getState().start({ greet }), 150);
    return () => window.clearTimeout(t);
  }, [autoStart, greet]);

  // Leaving the chat ends the conversation; Escape ends it too.
  useEffect(
    () => () => {
      if (useVoice.getState().phase !== 'off') useVoice.getState().stop();
    },
    [],
  );
  useEffect(() => {
    if (!on) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') stop();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [on, stop]);

  if (!voiceEnabled && !on) return null;

  if (!on) {
    return (
      <div className="flex items-center justify-end gap-3 px-5 py-2.5" style={{ borderBottom: '1px solid var(--color-border)' }}>
        {error && (
          <span className="text-[13px] truncate" role="status" style={{ color: 'var(--color-text-secondary)' }}>
            {error}
          </span>
        )}
        <button type="button" className="jos-btn h-9 px-3.5 gap-2" onClick={() => void start()} title={`Talk to ${assistantName}`}>
          <Mic size={15} />
          Talk
        </button>
      </div>
    );
  }

  const canInterrupt = phase === 'speaking' || phase === 'thinking' || phase === 'transcribing';
  return (
    <div
      className="flex items-center gap-4 px-5 py-2.5"
      style={{ borderBottom: '1px solid var(--color-border)', background: 'rgba(17,25,32,0.7)' }}
    >
      <button
        type="button"
        onClick={interrupt}
        className="shrink-0 cursor-pointer rounded-full"
        aria-label={canInterrupt ? 'Interrupt and listen' : 'Voice conversation'}
        title={canInterrupt ? 'Interrupt and listen' : undefined}
      >
        <IntelligenceCore state={coreState} size={64} compact />
      </button>
      <div className="min-w-0 flex-1" aria-live="polite">
        <div className="text-[14px] font-medium" style={{ color: 'var(--color-text)' }}>
          {PHASE_TEXT[phase]}
        </div>
        <div className="text-[13px] truncate" style={{ color: 'var(--color-text-tertiary)' }}>
          {error
            ? error
            : said
              ? `${assistantName}: “${said}”`
              : heard
                ? `You said: “${heard}”`
                : `Speak naturally. ${assistantName} replies when you pause.`}
        </div>
      </div>
      {canInterrupt && (
        <button type="button" className="jos-btn h-9 px-3 gap-2" onClick={interrupt}>
          <Hand size={15} />
          Interrupt
        </button>
      )}
      <button type="button" className="jos-btn h-9 px-3 gap-2" onClick={() => stop()} title="End voice (Esc)">
        <Square size={13} />
        End
      </button>
    </div>
  );
}
