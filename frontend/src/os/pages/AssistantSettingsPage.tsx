import { useEffect, useState, type ReactNode } from 'react';
import { Info } from 'lucide-react';
import { toast } from 'sonner';
import { platformApi, type AssistantSettings } from '../workspace/platform-api';
import { useCurrentWorkspace, useSession } from '../workspace/session';

type Tab = 'personality' | 'voice' | 'ai' | 'privacy';
const TABS: { id: Tab; label: string }[] = [
  { id: 'personality', label: 'Personality' },
  { id: 'voice', label: 'Voice' },
  { id: 'ai', label: 'AI provider' },
  { id: 'privacy', label: 'Privacy' },
];

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="grid gap-2 sm:grid-cols-[260px_1fr] sm:gap-8 py-4" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
      <div>
        <div className="text-[15px]" style={{ color: 'var(--color-text)' }}>{label}</div>
        {hint && <div className="text-[13px] mt-1" style={{ color: 'var(--color-text-tertiary)' }}>{hint}</div>}
      </div>
      <div className="max-w-[440px]">{children}</div>
    </div>
  );
}

function Segmented<T extends string>({ value, options, onChange, disabled }: {
  value: T;
  options: { id: T; label: string }[];
  onChange: (v: T) => void;
  disabled?: boolean;
}) {
  return (
    <div className="inline-flex p-1 rounded-xl gap-1" style={{ border: '1px solid var(--color-border)', background: 'var(--color-input-bg)' }}>
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          disabled={disabled}
          aria-pressed={value === o.id}
          onClick={() => onChange(o.id)}
          className="h-8 px-3.5 rounded-lg text-[14px] cursor-pointer disabled:cursor-default"
          style={{
            background: value === o.id ? 'rgba(128,220,232,0.12)' : 'transparent',
            color: value === o.id ? 'var(--color-text)' : 'var(--color-text-secondary)',
          }}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Toggle({ checked, onChange, disabled, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="relative w-11 h-6 rounded-full cursor-pointer transition-colors disabled:cursor-default"
      style={{ background: checked ? 'var(--color-accent)' : 'rgba(128,220,232,0.12)' }}
    >
      <span
        className="absolute top-0.5 w-5 h-5 rounded-full transition-all"
        style={{ left: checked ? 22 : 2, background: checked ? 'var(--color-on-accent)' : 'var(--color-text-secondary)' }}
      />
    </button>
  );
}

export function AssistantSettingsPage() {
  const user = useSession((s) => s.user);
  const workspace = useCurrentWorkspace();
  const [tab, setTab] = useState<Tab>('personality');
  const [settings, setSettings] = useState<AssistantSettings | null>(null);
  const [saved, setSaved] = useState<string>('');
  const [canEdit, setCanEdit] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!user || !workspace) return;
    setSettings(null);
    platformApi
      .settings(user.id, workspace.id)
      .then((r) => {
        setSettings(r.settings);
        setSaved(JSON.stringify(r.settings));
        setCanEdit(r.can_edit);
      })
      .catch((e) => toast.error(e instanceof Error ? e.message : String(e)));
  }, [user, workspace]);

  if (!user || !workspace) {
    return <div className="p-10 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>Choose a workspace to see its assistant settings.</div>;
  }

  const dirty = settings !== null && JSON.stringify(settings) !== saved;
  const ro = !canEdit;
  const update = <K extends keyof AssistantSettings>(group: K, patch: Partial<AssistantSettings[K]>) =>
    setSettings((s) => (s ? { ...s, [group]: { ...s[group], ...patch } } : s));

  const save = async () => {
    if (!settings) return;
    setBusy(true);
    try {
      const r = await platformApi.saveSettings(user.id, workspace.id, settings);
      setSettings(r.settings);
      setSaved(JSON.stringify(r.settings));
      toast.success('Settings saved');
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[1000px] px-6 lg:px-10 py-8">
        <div className="jos-label">{workspace.name}</div>
        <h1 className="mt-2 text-[28px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>Assistant settings</h1>
        <p className="mt-1.5 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
          How the assistant behaves in this workspace only. Every business can have its own name, voice, AI provider and privacy rules.
        </p>

        <div
          className="mt-5 flex items-start gap-3 p-4 rounded-xl text-[14px]"
          style={{ border: '1px solid rgba(217,178,111,0.28)', background: 'rgba(217,178,111,0.06)', color: 'var(--color-text-secondary)' }}
        >
          <Info size={17} className="shrink-0 mt-0.5" style={{ color: 'var(--color-warning)' }} />
          <span>
            Design preview. These choices are saved now and take effect when voice and AI providers are connected in a later phase.
            Nothing here sends data anywhere yet.
            {ro && ' You can view these settings; only owners and admins can change them.'}
          </span>
        </div>

        <div className="mt-6 flex gap-1 border-b" style={{ borderColor: 'var(--color-border)' }} role="tablist">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => setTab(t.id)}
              className="relative h-11 px-4 text-[15px] cursor-pointer"
              style={{ color: tab === t.id ? 'var(--color-text)' : 'var(--color-text-secondary)' }}
            >
              {t.label}
              {tab === t.id && <span className="absolute left-3 right-3 -bottom-px h-[2px] rounded" style={{ background: 'var(--color-accent)' }} />}
            </button>
          ))}
        </div>

        {!settings ? (
          <p className="py-10 text-[15px]" style={{ color: 'var(--color-text-tertiary)' }}>Loading…</p>
        ) : (
          <div className="jos-panel mt-6 px-6 pb-2 pt-1">
            {tab === 'personality' && (
              <>
                <Row label="Assistant name" hint="What the assistant calls itself in this workspace.">
                  <input className="jos-input" disabled={ro} maxLength={40} value={settings.personality.assistant_name} onChange={(e) => update('personality', { assistant_name: e.target.value })} />
                </Row>
                <Row label="How to address you" hint="Leave blank to use your name.">
                  <input className="jos-input" disabled={ro} maxLength={60} placeholder="e.g. Sir, Boss, or a first name" value={settings.personality.address_user_as} onChange={(e) => update('personality', { address_user_as: e.target.value })} />
                </Row>
                <Row label="Tone">
                  <Segmented disabled={ro} value={settings.personality.formality} onChange={(v) => update('personality', { formality: v })} options={[{ id: 'formal', label: 'Formal' }, { id: 'balanced', label: 'Balanced' }, { id: 'casual', label: 'Casual' }]} />
                </Row>
                <Row label="Humour">
                  <Segmented disabled={ro} value={settings.personality.humor} onChange={(v) => update('personality', { humor: v })} options={[{ id: 'none', label: 'None' }, { id: 'dry', label: 'Dry' }, { id: 'playful', label: 'Playful' }]} />
                </Row>
                <Row label="Detail">
                  <Segmented disabled={ro} value={settings.personality.verbosity} onChange={(v) => update('personality', { verbosity: v })} options={[{ id: 'brief', label: 'Brief' }, { id: 'balanced', label: 'Balanced' }, { id: 'detailed', label: 'Detailed' }]} />
                </Row>
                <Row label="Standing instructions" hint="Anything the assistant should always keep in mind here.">
                  <textarea className="jos-input" rows={4} disabled={ro} maxLength={4000} value={settings.personality.notes} onChange={(e) => update('personality', { notes: e.target.value })} />
                </Row>
              </>
            )}
            {tab === 'voice' && (
              <>
                <Row label="Voice conversation" hint="Speak to the assistant and hear it reply.">
                  <Toggle label="Voice conversation" disabled={ro} checked={settings.voice.enabled} onChange={(v) => update('voice', { enabled: v })} />
                </Row>
                <Row label="Speech recognition" hint="Local keeps audio on this computer.">
                  <select className="jos-input" disabled={ro} value={settings.voice.stt_backend} onChange={(e) => update('voice', { stt_backend: e.target.value as AssistantSettings['voice']['stt_backend'] })}>
                    <option value="auto">Automatic</option>
                    <option value="faster-whisper">Local (Whisper)</option>
                    <option value="openai">OpenAI</option>
                    <option value="deepgram">Deepgram</option>
                  </select>
                </Row>
                <Row label="Speech voice engine">
                  <select className="jos-input" disabled={ro} value={settings.voice.tts_backend} onChange={(e) => update('voice', { tts_backend: e.target.value as AssistantSettings['voice']['tts_backend'] })}>
                    <option value="auto">Automatic</option>
                    <option value="kokoro">Local (Kokoro)</option>
                    <option value="openai_tts">OpenAI</option>
                    <option value="cartesia">Cartesia</option>
                    <option value="elevenlabs">ElevenLabs</option>
                  </select>
                </Row>
                <Row label="Voice" hint="A voice name or ID from the chosen engine. Previews arrive with voice support.">
                  <input className="jos-input" disabled={ro} maxLength={120} placeholder="e.g. a British English voice" value={settings.voice.voice_id} onChange={(e) => update('voice', { voice_id: e.target.value })} />
                </Row>
                <Row label="Speaking speed">
                  <div className="flex items-center gap-4">
                    <input type="range" min={0.5} max={2} step={0.05} disabled={ro} value={settings.voice.speed} onChange={(e) => update('voice', { speed: Number(e.target.value) })} className="flex-1 accent-[#80DCE8]" aria-label="Speaking speed" />
                    <span className="jos-mono text-[14px] w-12 text-right" style={{ color: 'var(--color-text-secondary)' }}>{settings.voice.speed.toFixed(2)}×</span>
                  </div>
                </Row>
                <Row label="Wake word" hint="Listen for the assistant's name without pressing a button.">
                  <Toggle label="Wake word" disabled={ro} checked={settings.voice.wake_word} onChange={(v) => update('voice', { wake_word: v })} />
                </Row>
              </>
            )}
            {tab === 'ai' && (
              <>
                <Row label="Provider" hint="Local runs on this computer. Cloud providers need an API key, added later.">
                  <select className="jos-input" disabled={ro} value={settings.ai.provider} onChange={(e) => update('ai', { provider: e.target.value as AssistantSettings['ai']['provider'] })}>
                    <option value="auto">Automatic</option>
                    <option value="local">Local only</option>
                    <option value="anthropic">Anthropic (Claude)</option>
                    <option value="openai">OpenAI</option>
                    <option value="google">Google</option>
                    <option value="openrouter">OpenRouter</option>
                  </select>
                </Row>
                <Row label="Default model" hint="Leave blank to let the system choose.">
                  <input className="jos-input" disabled={ro} maxLength={200} value={settings.ai.default_model} onChange={(e) => update('ai', { default_model: e.target.value })} />
                </Row>
                <Row label="Allow cloud models" hint="When off, nothing from this workspace is sent to a cloud AI.">
                  <Toggle label="Allow cloud models" disabled={ro} checked={settings.ai.allow_cloud} onChange={(v) => update('ai', { allow_cloud: v })} />
                </Row>
                <Row label="Monthly budget (USD)" hint="Blank for no limit.">
                  <input
                    className="jos-input"
                    type="number"
                    min={0}
                    step={1}
                    disabled={ro}
                    value={settings.ai.monthly_budget_usd ?? ''}
                    onChange={(e) => update('ai', { monthly_budget_usd: e.target.value === '' ? null : Math.max(0, Number(e.target.value)) })}
                  />
                </Row>
              </>
            )}
            {tab === 'privacy' && (
              <>
                <Row label="Data handling" hint="Local only keeps every prompt and file on this computer.">
                  <select className="jos-input" disabled={ro} value={settings.privacy.data_retention} onChange={(e) => update('privacy', { data_retention: e.target.value as AssistantSettings['privacy']['data_retention'] })}>
                    <option value="standard">Standard</option>
                    <option value="zero_retention_providers">Zero-retention providers only</option>
                    <option value="local_only">Local only</option>
                  </select>
                </Row>
                <Row label="Share memory with other workspaces" hint="Off keeps what the assistant learns here inside this business.">
                  <Toggle label="Share memory" disabled={ro} checked={settings.privacy.share_memory_across_workspaces} onChange={(v) => update('privacy', { share_memory_across_workspaces: v })} />
                </Row>
              </>
            )}
          </div>
        )}

        {!ro && settings && (
          <div className="mt-5 flex items-center justify-end gap-3">
            {dirty && <span className="text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>Unsaved changes</span>}
            <button type="button" className="jos-btn" disabled={!dirty || busy} onClick={() => setSettings(JSON.parse(saved))}>Discard</button>
            <button type="button" className="jos-btn jos-btn-primary" disabled={!dirty || busy} onClick={save}>{busy ? 'Saving…' : 'Save settings'}</button>
          </div>
        )}
      </div>
    </div>
  );
}
