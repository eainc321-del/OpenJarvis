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

async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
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

export const personalApi = {
  status: () => call<{ initialized: boolean; profile: Profile | null }>('/status'),
  setName: (display_name: string) => call<Profile>('/profile', 'PUT', { display_name }),
  settings: () => call<{ settings: AssistantSettings; applied: boolean }>('/settings'),
  saveSettings: (settings: AssistantSettings) =>
    call<{ settings: AssistantSettings; applied: boolean }>('/settings', 'PUT', settings),
};
