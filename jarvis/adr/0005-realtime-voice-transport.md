# ADR 0005: Real-time voice transport

- **Status:** Proposed (to be finalised at the start of Phase 3)
- **Date:** 2026-12-17

## Context

Current voice is request/response:
- record, upload a file, transcribe it, run the agent, synthesize the whole reply as a WAV, then play it;
- no streaming, no barge-in (interrupting the assistant), no voice-activity detection in the browser, and no wake word.

The target is natural conversation: under about 800 ms from the end of speech to the first audio, interruptible, and in a consistent British voice.

The existing pieces are worth keeping:
- the backend registries (STT: faster-whisper, OpenAI, Deepgram; TTS: Kokoro, OpenAI, Cartesia, ElevenLabs);
- the British defaults (Kokoro `bm_george`, Cartesia's butler-style voice);
- the sentence-prefetch logic in `cli/_voice_chat.py`.

## Options

| Option | Pros | Cons |
|---|---|---|
| A. LiveKit (WebRTC) + LiveKit Agents (Python) | Open source, self-hostable or cloud; built-in voice-activity detection, turn detection, interruption, echo cancellation; plugins for Deepgram, Cartesia, ElevenLabs, OpenAI | New service to run; learning curve |
| B. Custom WebSocket audio streaming | No new service | Months of audio engineering (jitter, echo cancellation, interruption) we would build ourselves |
| C. Speech-to-speech realtime APIs (OpenAI Realtime, Gemini Live) | Lowest latency | Less control over tools and approvals; voice choice tied to vendor; higher cost |

## Proposed decision

- **Option A** as the main path. Existing OpenJarvis agents act as the language-model step in the LiveKit pipeline. Streaming STT and TTS adapters are added to the existing registries, keeping their batch methods.
- **Option C** may be offered later as an optional "fast mode".
- Voice state (listening, thinking, speaking, audio level) is published on the existing `/v1/agents/events` WebSocket bus to drive the animated core.
- **Cloud defaults:** Deepgram streaming STT, plus ElevenLabs or Cartesia with a licensed British voice (master plan decision 5). **Local fallback:** faster-whisper plus Kokoro `bm_george`.
- No cloning of real people's voices.
