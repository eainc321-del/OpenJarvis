# ADR 0009: Voice conversation, first version

- **Status:** Accepted
- **Date:** 2026-12-17
- **Relates to:** ADR 0005 (real-time voice transport), which stays the long-term plan

## Context

The owner wanted to talk to the assistant and hear it answer before any other work. ADR 0005 plans a LiveKit pipeline with streaming speech, but that is a new service and weeks of work. The upstream server already has working batch endpoints:
- `/v1/speech/transcribe` (faster-whisper locally, or OpenAI / Deepgram);
- `/v1/speech/synthesize` (Kokoro locally, or ElevenLabs / OpenAI / Cartesia).

The owner also asked for a voice like Alfred in The Dark Knight. Copying Michael Caine's voice is not allowed (master plan: no cloning of real people's voices), and ElevenLabs forbids it too. Instead we designed an original voice of the same type on ElevenLabs: an older London gentleman and family butler, deep, warm and dry. It is called **Butler**, ID `PX2XsmX6lYdad797Q88G`.

## Decision

A hands-free conversation loop in the browser, built on the existing endpoints:

1. **Listen.** The browser records the microphone (with echo cancellation). A simple voice-activity detector with an adaptive noise floor starts the turn when speech begins and ends it after about 1.1 s of silence.
2. **Transcribe** with `/v1/speech/transcribe`. Silence and Whisper's usual noise outputs are ignored.
3. **Answer.** The text goes through the normal chat input, so the conversation is saved like any typed chat. The personality settings are sent as a system message, plus an instruction to answer in plain spoken sentences.
4. **Speak.** Sentences are sent to `/v1/speech/synthesize` as soon as they are complete, while the reply is still streaming. The next sentence is fetched while the current one plays.
5. **Repeat** until the owner presses End or Escape, or stays quiet for 20 s. Interrupt (or tapping the core) stops speech and listens again.

The intelligence core follows each phase (listening, thinking, speaking) and moves with the real microphone or voice level.

The Assistant page settings drive the server (`openjarvis.personal.voice`):
- they win over `config.toml`;
- changes apply on the next request, with no restart;
- "local only" privacy keeps speech on the computer.

The default voice is Butler on ElevenLabs. Each person pastes their own ElevenLabs key on the Assistant page. The key is stored in `personal-secrets.json` (mode 0600) and never returned by the API. Without a key, or if ElevenLabs fails, the free local British voice (Kokoro `bm_george`) answers instead.

## Consequences

- Latency is batch-level:
  - about 2 to 5 s from the end of speech to the first audio on a typical CPU with local Whisper;
  - faster with Deepgram or a GPU.
  ADR 0005's streaming pipeline remains the way to reach under 1 s.
- Interrupting needs a tap; talking over the assistant does not stop it, which avoids the voice interrupting itself through the speakers.
- The Butler voice belongs to the ElevenLabs account that made it. Family members using their own ElevenLabs account need the voice shared to them (or their own copy). Otherwise synthesis fails and falls back to the local voice.
- No wake word yet.
