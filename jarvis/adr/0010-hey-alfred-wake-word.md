# ADR 0010: "Hey Alfred" wake word on Windows

- **Status:** Accepted
- **Date:** 2026-12-17
- **Relates to:** ADR 0009 (voice conversation), ADR 0008 (one private install per person)

## Context

The owner wants Alfred to start from nothing when they say "Hey Alfred": the app isn't open, and it opens, greets them and listens. The owner uses Windows. Each family member gets their own install (ADR 0008), so setup must be a single double-click with no admin rights.

A browser tab can't listen while it is closed, so listening has to happen in a small program that runs outside the app. Sending audio to a cloud service all day is not acceptable for privacy, so detection must run on the computer.

## Decision

### A background listener (`python -m openjarvis.wake`)

- **Starts at login** through a `.vbs` file in the person's Startup folder. That needs no admin rights and opens no console window. The macOS and Linux equivalents are a LaunchAgent and an autostart entry.
- **Shows a tray icon** (pystray) with Open, Pause/Resume and Quit.
- **Detects in two steps:**
  1. **A small "Hey Alfred" model.** The microphone is turned into openWakeWord-style speech embeddings: a mel spectrogram, then Google's speech_embedding model, giving 96 numbers every 80 ms. A small network scores the last 1.28 s of embeddings. We port the feature code (Apache-2.0) and ship its two ONNX models rather than depending on the `openwakeword` package, because newer releases no longer bundle them.
  2. **A double-check** with faster-whisper `base.en`. It runs 0.4 s after the detector fires, so the whole name is in the audio, on the last 2.6 s. The transcription must contain "Alfred" or a close spelling. The check always has the last word. Only when Whisper can't run at all does the score alone decide. (`tiny.en` was tried and rejected too many real "Hey Alfred"s.)
- **On wake:**
  - It plays a short two-note chime.
  - It starts the server if it isn't running (hidden, logging to `~/.openjarvis/logs/server.log`).
  - If an app window is open, it tells the window through the server and brings it to the front. Otherwise it opens Edge or Chrome as a full-screen app window at `/chat?talk=1&greet=1`.
- **Steps aside** while a conversation is running, so Alfred's own voice can't wake it. It also waits 4 s after each wake.

### Server routes (`/v1/personal/wake/…`)

- `GET /state`: the wake settings, whether a conversation is running, how many windows are open, and whether a listener has checked in recently.
- `POST /heartbeat`: the listener checks in.
- `POST /trigger`: sends a `wake` event to every open window and returns how many got it.
- `PUT /busy`: the app reports when a conversation starts and stops.
- `GET /events`: the stream each app window listens on (server-sent events).

These routes are on the local server, which only the owner's computer can reach.

### App

- Woken by "Hey Alfred", the app greets the owner by time of day ("Good evening, sir. What can I do for you?"), or with their own greeting, then listens as in ADR 0009.
- A second "Hey Alfred" while it is talking interrupts it.
- The default assistant name is now **Alfred**, and the window title follows the name.
- Assistant → Voice has the wake-word switch, a sensitivity slider, the greeting, and the listener's status.

### Training the model

The model was trained in the cloud development container on synthetic data:

- **Positives:** about 2,700 "Hey Alfred" clips from 904 Piper voices.
- **Negatives:** about 6,300 clips of similar-sounding phrases ("Hey Alex", "Alfredo", "Hey Jarvis", "Alfred" alone) and everyday sentences.
- **Augmentation:** noise, room echo, microphone EQ, level changes and background talk.
- **General negatives:** about 780,000 windows of openWakeWord's precomputed ACAV100M features.

The classifier has two hidden layers of 128 with dropout, trained for 16k steps with softened targets so its scores spread out. The training script is a dev-only scratch tool and isn't shipped.

**Measured results** (default sensitivity, detector plus double-check). "Unseen" means voices it never trained on: 90 held-out Piper speakers, and Kokoro, a different speech engine.

| Test | Woke |
|---|---|
| "Hey Alfred", unseen voices, quiet room (noise 15–30 dB below speech) | 90% Piper, 98% Kokoro |
| "Hey Alfred", unseen voices, hard conditions (noise down to 3 dB, room echo, cheap-mic EQ, background talk) | 80% Piper, 89% Kokoro |
| Similar phrases and everyday sentences ("Hey Alex", "Hey Jarvis", "Alfredo", …) | 0%, apart from phrases that really contain "Hey Alfred" ("Hey Alfred's dog", "Hey all, Fred") |
| About 11 hours of real-world audio (openWakeWord's validation set, detector only) | 2–5 detector hits an hour, each then rejected unless the name was said |
| Files played through the real listener: three voices saying it, plus "Hey Alex", "Hey Jarvis", "alfredo" and three ElevenLabs Butler lines | 3/3 woke, 0/6 false |

A file played through the real listener with the server and a browser open made the window greet and start listening.

### Windows install

`scripts/windows/Install Alfred.cmd` runs `install-alfred.ps1`, which:

- installs uv, Node.js and Ollama with winget if they're missing;
- copies the app to `%LOCALAPPDATA%\Alfred\app`;
- installs the Python packages, including the new `wake` extra;
- builds the app's screens;
- pulls a small local model;
- optionally saves an Anthropic key for the Windows account;
- registers and starts the listener;
- adds an Alfred shortcut on the desktop.

Running it again updates the app. `Uninstall Alfred.cmd` removes everything except the person's data. `scripts/windows/README.md` is the plain-language guide.

## Consequences

- **It hasn't been tested on a real Windows PC.** The scripts parse with PowerShell 7 and pass PSScriptAnalyzer apart from style warnings. The listener's logic, routes and app flow are tested on Linux.
- **The model was trained only on computer-generated voices.** Real voices, accents and microphones may need the sensitivity slider moved. The Whisper double-check keeps false wakes rare even at high sensitivity.
- **Licensing:** the negative features are CC BY-NC-SA 4.0, so `hey_alfred.onnx` is for personal and family use (see `src/openjarvis/wake/resources/NOTICE.md`). A commercial release would retrain it without them.
- **Limits:** it only works while the PC is on, signed in and unlocked, and the microphone is held open by the listener all the time. Windows shows the microphone-in-use indicator.
- **Not covered:** custom wake words chosen in the app (each needs its own model), and voice enrollment for one person.
