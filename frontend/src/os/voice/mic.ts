// jarvis-os: record one spoken turn from the microphone.
//
// Recording starts when the person starts talking and stops after a short
// pause, so a conversation needs no button presses. The noise floor is
// measured as we go, so a fan or a quiet room both work.

export interface Turn {
  audio: Blob;
  filename: string;
}

export interface ListenOptions {
  signal: AbortSignal;
  /** 0–1 microphone level, for the core's animation. */
  onLevel?: (level: number) => void;
  /** Called once speech is heard. */
  onSpeech?: () => void;
  /** How long a pause ends the turn. */
  silenceMs?: number;
  /** Give up if nobody speaks for this long. Resolves with null. */
  waitMs?: number;
  maxMs?: number;
}

let shared: { stream: MediaStream; ctx: AudioContext } | null = null;

/** Ask for the microphone once and keep it for the conversation. */
export async function openMic(): Promise<void> {
  if (shared && shared.stream.getAudioTracks().some((t) => t.readyState === 'live')) return;
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('This browser cannot use a microphone here. Open the app at http://localhost or over https.');
  }
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  shared = { stream, ctx: new AudioContext() };
}

export function closeMic(): void {
  if (!shared) return;
  shared.stream.getTracks().forEach((t) => t.stop());
  void shared.ctx.close();
  shared = null;
}

function pickMime(): string {
  for (const type of ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']) {
    if (typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(type)) return type;
  }
  return '';
}

/** Record until the person stops talking. Null if nobody spoke. */
export async function listenForTurn(opts: ListenOptions): Promise<Turn | null> {
  await openMic();
  const { stream, ctx } = shared!;
  if (ctx.state === 'suspended') await ctx.resume();

  const silenceMs = opts.silenceMs ?? 1100;
  const waitMs = opts.waitMs ?? 20000;
  const maxMs = opts.maxMs ?? 30000;

  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  source.connect(analyser);
  const buf = new Float32Array(analyser.fftSize);

  const mime = pickMime();
  const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks: Blob[] = [];
  recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  recorder.start(250);

  return new Promise<Turn | null>((resolve, reject) => {
    const started = performance.now();
    let floor = 0.01;
    let speechAt = 0;
    let loudFor = 0;
    let lastLoud = 0;
    let last = started;
    let timer = 0;
    let finished = false;

    const finish = (spoke: boolean) => {
      if (finished) return;
      finished = true;
      window.clearInterval(timer);
      opts.signal.removeEventListener('abort', onAbort);
      source.disconnect();
      opts.onLevel?.(0);
      recorder.onstop = () => {
        if (!spoke || opts.signal.aborted) return resolve(null);
        const type = recorder.mimeType || mime || 'audio/webm';
        const ext = type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm';
        resolve({ audio: new Blob(chunks, { type }), filename: `turn.${ext}` });
      };
      if (recorder.state !== 'inactive') recorder.stop();
      else recorder.onstop?.(new Event('stop'));
    };
    const onAbort = () => finish(false);
    opts.signal.addEventListener('abort', onAbort);

    timer = window.setInterval(() => {
      try {
        const now = performance.now();
        const dt = now - last;
        last = now;
        analyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);

        // Track the room's background level while nobody is talking.
        if (!speechAt) floor = floor * 0.95 + Math.min(rms, 0.05) * 0.05;
        const threshold = Math.max(0.012, floor * 2.8);
        const loud = rms > threshold;
        opts.onLevel?.(Math.min(1, rms / 0.12));

        if (loud) {
          loudFor += dt;
          lastLoud = now;
          // A short burst (a click, a cough) isn't speech.
          if (!speechAt && loudFor > 180) {
            speechAt = now;
            opts.onSpeech?.();
          }
        } else if (!speechAt) {
          loudFor = Math.max(0, loudFor - dt);
        }

        if (speechAt && now - lastLoud > silenceMs) finish(true);
        else if (speechAt && now - speechAt > maxMs) finish(true);
        else if (!speechAt && now - started > waitMs) finish(false);
      } catch (e) {
        finished = true;
        window.clearInterval(timer);
        reject(e);
      }
    }, 50);
  });
}
