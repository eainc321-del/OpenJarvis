// jarvis-os: the Voice tab of the Assistant page.
import { useEffect, useState } from 'react';
import { KeyRound, Play } from 'lucide-react';
import { toast } from 'sonner';
import { synthesizeSpeech } from '../../lib/api';
import { BUTLER_VOICE_ID, personalApi, wakeApi, type AssistantSettings, type ElevenLabsStatus, type WakeState } from '../personal/api';
import { Row, Toggle } from '../ui/form';

type Voice = AssistantSettings['voice'];

/** Ready-made voices. Kokoro voices are free and run on this computer. */
const PRESETS: { id: string; label: string; note: string; tts_backend: Voice['tts_backend']; voice_id: string }[] = [
  { id: 'butler', label: 'Butler', note: 'Older British gentleman · ElevenLabs', tts_backend: 'elevenlabs', voice_id: BUTLER_VOICE_ID },
  { id: 'george', label: 'George', note: 'British male · free, on this computer', tts_backend: 'kokoro', voice_id: 'bm_george' },
  { id: 'lewis', label: 'Lewis', note: 'British male · free, on this computer', tts_backend: 'kokoro', voice_id: 'bm_lewis' },
  { id: 'emma', label: 'Emma', note: 'British female · free, on this computer', tts_backend: 'kokoro', voice_id: 'bf_emma' },
];

const presetFor = (v: Voice) =>
  PRESETS.find((p) => p.tts_backend === v.tts_backend && p.voice_id === v.voice_id)?.id ?? 'custom';

const SAMPLE = 'Good evening. Everything is in order, and I am ready whenever you are.';

export function VoiceTab({
  settings,
  update,
  dirty,
  save,
}: {
  settings: AssistantSettings;
  update: (patch: Partial<Voice>) => void;
  dirty: boolean;
  save: () => Promise<boolean>;
}) {
  const v = settings.voice;
  const [preset, setPreset] = useState(() => presetFor(v));
  const [key, setKey] = useState('');
  const [keyStatus, setKeyStatus] = useState<ElevenLabsStatus | null>(null);
  const [playing, setPlaying] = useState(false);
  const localOnly = settings.privacy.data_retention === 'local_only';
  const name = settings.personality.assistant_name || 'Alfred';
  const [wake, setWake] = useState<WakeState | null>(null);
  useEffect(() => {
    const check = () => wakeApi.state().then(setWake).catch(() => {});
    check();
    const t = window.setInterval(check, 10000);
    return () => window.clearInterval(t);
  }, []);

  useEffect(() => {
    personalApi.elevenlabsStatus().then(setKeyStatus).catch(() => {});
  }, []);

  const choose = (id: string) => {
    setPreset(id);
    const p = PRESETS.find((x) => x.id === id);
    if (p) update({ tts_backend: p.tts_backend, voice_id: p.voice_id });
  };

  const saveKey = async (value: string) => {
    try {
      setKeyStatus(await personalApi.setElevenlabsKey(value));
      setKey('');
      toast.success(value ? 'ElevenLabs key saved on this computer' : 'ElevenLabs key removed');
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };

  const playSample = async () => {
    if (dirty && !(await save())) return;
    setPlaying(true);
    try {
      const blob = await synthesizeSpeech(SAMPLE);
      const audio = new Audio(URL.createObjectURL(blob));
      audio.onended = () => {
        URL.revokeObjectURL(audio.src);
        setPlaying(false);
      };
      await audio.play();
    } catch (e) {
      setPlaying(false);
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };

  const usesEleven = v.tts_backend === 'elevenlabs';
  return (
    <>
      <Row label="Voice conversation" hint="Talk to the assistant and hear it reply. Start from Talk on the Command or Chat screen.">
        <Toggle label="Voice conversation" checked={v.enabled} onChange={(enabled) => update({ enabled })} />
      </Row>

      <Row label="Voice" hint="How the assistant sounds.">
        <div className="grid gap-2" role="radiogroup" aria-label="Voice">
          {[...PRESETS, { id: 'custom', label: 'Custom', note: 'Another engine or voice ID' }].map((p) => (
            <button
              key={p.id}
              type="button"
              role="radio"
              aria-checked={preset === p.id}
              onClick={() => choose(p.id)}
              className="flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-xl text-left cursor-pointer"
              style={{
                border: `1px solid ${preset === p.id ? 'rgba(128,220,232,0.45)' : 'var(--color-border)'}`,
                background: preset === p.id ? 'rgba(128,220,232,0.08)' : 'var(--color-input-bg)',
              }}
            >
              <span className="text-[15px]" style={{ color: 'var(--color-text)' }}>{p.label}</span>
              <span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{p.note}</span>
            </button>
          ))}
        </div>
        {preset === 'custom' && (
          <div className="grid gap-2 mt-3">
            <select className="jos-input" aria-label="Voice engine" value={v.tts_backend} onChange={(e) => update({ tts_backend: e.target.value as Voice['tts_backend'] })}>
              <option value="auto">Automatic</option>
              <option value="kokoro">Local (Kokoro)</option>
              <option value="elevenlabs">ElevenLabs</option>
              <option value="openai_tts">OpenAI</option>
              <option value="cartesia">Cartesia</option>
            </select>
            <input className="jos-input" aria-label="Voice ID" maxLength={120} placeholder="Voice ID from that engine" value={v.voice_id} onChange={(e) => update({ voice_id: e.target.value })} />
          </div>
        )}
        <button type="button" className="jos-btn h-9 px-3 gap-2 mt-3" disabled={playing} onClick={() => void playSample()}>
          <Play size={14} />
          {playing ? 'Playing…' : dirty ? 'Save and play a sample' : 'Play a sample'}
        </button>
        {localOnly && usesEleven && (
          <p className="text-[13px] mt-2" style={{ color: 'var(--color-warning)' }}>
            Privacy is set to “local only”, so the free local voice is used instead.
          </p>
        )}
      </Row>

      <Row
        label="ElevenLabs key"
        hint="Needed for the Butler voice. Stored only on this computer and never shown again. Without it, the free local voice is used."
      >
        <div className="text-[14px] mb-2 flex items-center gap-2" style={{ color: 'var(--color-text-secondary)' }}>
          <KeyRound size={14} />
          {keyStatus === null
            ? 'Checking…'
            : keyStatus.from_environment
              ? 'Set by the computer’s environment (ELEVENLABS_API_KEY).'
              : keyStatus.configured
                ? 'A key is saved.'
                : 'No key saved.'}
        </div>
        {!keyStatus?.from_environment && (
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (key.trim()) void saveKey(key.trim());
            }}
          >
            <input
              className="jos-input flex-1"
              type="password"
              autoComplete="off"
              aria-label="ElevenLabs API key"
              placeholder={keyStatus?.configured ? 'Replace the saved key' : 'Paste your ElevenLabs API key'}
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
            <button type="submit" className="jos-btn" disabled={!key.trim()}>Save key</button>
            {keyStatus?.configured && (
              <button type="button" className="jos-btn" onClick={() => void saveKey('')}>Remove</button>
            )}
          </form>
        )}
      </Row>

      <Row label="Speech recognition" hint="How your speech becomes text. Local keeps your audio on this computer.">
        <select className="jos-input" value={v.stt_backend} onChange={(e) => update({ stt_backend: e.target.value as Voice['stt_backend'] })}>
          <option value="auto">Automatic (local first)</option>
          <option value="faster-whisper">Local (Whisper)</option>
          <option value="openai">OpenAI</option>
          <option value="deepgram">Deepgram</option>
        </select>
      </Row>

      <Row label="Speaking speed">
        <div className="flex items-center gap-4">
          <input type="range" min={0.5} max={2} step={0.05} value={v.speed} onChange={(e) => update({ speed: Number(e.target.value) })} className="flex-1 accent-[#80DCE8]" aria-label="Speaking speed" />
          <span className="jos-mono text-[14px] w-12 text-right" style={{ color: 'var(--color-text-secondary)' }}>{v.speed.toFixed(2)}×</span>
        </div>
        {usesEleven && (
          <p className="text-[13px] mt-1" style={{ color: 'var(--color-text-tertiary)' }}>ElevenLabs allows 0.70× to 1.20×.</p>
        )}
      </Row>

      <Row
        label={`“Hey ${name}”`}
        hint={`Say “Hey ${name}” to open ${name} and start talking, even when the app is closed. Needs the wake-word listener from the setup (it shows as an icon by the clock).`}
      >
        <Toggle label="Wake word" checked={v.wake_word} onChange={(wake_word) => update({ wake_word })} />
        <div className="text-[13px] mt-2" style={{ color: 'var(--color-text-tertiary)' }}>
          {wake === null
            ? 'Checking the listener…'
            : wake.listener_running
              ? 'Listener is running on this computer.'
              : 'Listener isn’t running. Start “Alfred listener” or run the setup again.'}
        </div>
      </Row>

      {v.wake_word && (
        <>
          <Row label="Wake sensitivity" hint="Raise it if it misses you; lower it if it wakes up on its own.">
            <div className="flex items-center gap-4">
              <span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>Fewer false starts</span>
              <input type="range" min={0} max={1} step={0.05} value={v.wake_sensitivity} onChange={(e) => update({ wake_sensitivity: Number(e.target.value) })} className="flex-1 accent-[#80DCE8]" aria-label="Wake sensitivity" />
              <span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>Wakes more easily</span>
            </div>
          </Row>
          <Row label="Greeting" hint="What it says when it wakes up. Leave blank for one like “Good evening, sir. What can I do for you?”">
            <input className="jos-input" maxLength={200} placeholder="e.g. Welcome home, sir." value={v.greeting} onChange={(e) => update({ greeting: e.target.value })} />
          </Row>
        </>
      )}
    </>
  );
}
