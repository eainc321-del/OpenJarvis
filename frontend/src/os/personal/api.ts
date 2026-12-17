// jarvis-os: the owner's private profile and assistant settings (/v1/personal).
import { apiFetch } from '../../lib/api';

export interface Profile {
  display_name: string;
  created_at: number;
}

export interface AssistantSettings {
  personality: {
    assistant_name: string;
    address_user_as: string;
    formality: 'formal' | 'balanced' | 'casual';
    humor: 'none' | 'dry' | 'playful';
    verbosity: 'brief' | 'balanced' | 'detailed';
    notes: string;
  };
  voice: {
    enabled: boolean;
    stt_backend: 'auto' | 'faster-whisper' | 'openai' | 'deepgram';
    tts_backend: 'auto' | 'kokoro' | 'openai_tts' | 'cartesia' | 'elevenlabs';
    voice_id: string;
    speed: number;
    wake_word: boolean;
    wake_sensitivity: number;
    greeting: string;
  };
  ai: {
    provider: 'auto' | 'local' | 'anthropic' | 'openai' | 'google' | 'openrouter';
    default_model: string;
    allow_cloud: boolean;
    monthly_budget_usd: number | null;
  };
  privacy: {
    data_retention: 'standard' | 'zero_retention_providers' | 'local_only';
  };
}

export async function personalCall<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await apiFetch(`/v1/personal${path}`, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data: any = null;
  try {
    data = await res.json();
  } catch {
    /* empty body */
  }
  if (!res.ok) {
    const detail = data?.detail;
    throw new Error(
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: any) => d?.msg).filter(Boolean).join('; ')
          : `Request failed (${res.status})`,
    );
  }
  return data as T;
}

const call = personalCall;

export const personalApi = {
  status: () => call<{ initialized: boolean; profile: Profile | null }>('/status'),
  setName: (display_name: string) => call<Profile>('/profile', 'PUT', { display_name }),
  settings: () => call<{ settings: AssistantSettings; applied: string[] }>('/settings'),
  saveSettings: (settings: AssistantSettings) =>
    call<{ settings: AssistantSettings; applied: string[] }>('/settings', 'PUT', settings),
  systemPrompt: (voice: boolean) =>
    call<{ prompt: string }>(`/system-prompt?voice=${voice ? 'true' : 'false'}`),
  elevenlabsStatus: () => call<ElevenLabsStatus>('/voice/elevenlabs'),
  /** An empty key removes the saved one. The key is never sent back. */
  setElevenlabsKey: (api_key: string) =>
    call<ElevenLabsStatus>('/voice/elevenlabs', 'PUT', { api_key }),
};

export interface WakeState {
  enabled: boolean;
  sensitivity: number;
  busy: boolean;
  assistant_name: string;
  windows: number;
  /** The "Hey Alfred" listener checked in recently. */
  listener_running: boolean;
}

export const wakeApi = {
  state: () => call<WakeState>('/wake/state'),
};

export interface ElevenLabsStatus {
  configured: boolean;
  /** Set by whoever started the server; the saved key is then ignored. */
  from_environment: boolean;
}

/** The original ElevenLabs butler voice made for this project. */
export const BUTLER_VOICE_ID = 'PX2XsmX6lYdad797Q88G';

/**
 * A short name for the voice in use, e.g. "Butler". Pass whether an
 * ElevenLabs key is set: without one the local voice stands in.
 */
export function voiceLabel(s: AssistantSettings, elevenlabsKey = true): string {
  const v = s.voice;
  if (!v.enabled) return 'Off';
  const local = v.tts_backend === 'kokoro' || v.tts_backend === 'auto' || s.privacy.data_retention === 'local_only';
  if (v.tts_backend === 'elevenlabs' && !local && !elevenlabsKey) return 'Local (no ElevenLabs key)';
  if (local) return 'Local British';
  if (v.tts_backend === 'elevenlabs') return v.voice_id === BUTLER_VOICE_ID ? 'Butler' : 'ElevenLabs';
  return v.tts_backend === 'openai_tts' ? 'OpenAI' : 'Cartesia';
}
