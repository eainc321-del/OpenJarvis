// jarvis-os: speak a reply sentence by sentence.
//
// Each sentence is sent to the server's voice as soon as it is complete, and
// the next one is fetched while the current one plays, so the assistant starts
// talking before the whole reply has been written.

import { synthesizeSpeech } from '../../lib/api';

export interface SpeakerEvents {
  /** 0–1 level of the voice, for the core's animation. */
  onLevel?: (level: number) => void;
  onStart?: () => void;
  onError?: (error: Error) => void;
}

export class Speaker {
  private ctx = new AudioContext();
  private analyser = this.ctx.createAnalyser();
  private queue: Promise<AudioBuffer | null>[] = [];
  private abort = new AbortController();
  private playing = false;
  private source: AudioBufferSourceNode | null = null;
  private closed = false;
  private started = false;
  private ended = false;
  private idleWaiters: (() => void)[] = [];
  private meter = 0;

  constructor(private events: SpeakerEvents = {}) {
    this.analyser.fftSize = 512;
    this.analyser.connect(this.ctx.destination);
  }

  /** Queue a sentence. Synthesis starts now; playback keeps the order. */
  say(text: string): void {
    if (this.closed || !text.trim()) return;
    const job = synthesizeSpeech(text, { signal: this.abort.signal })
      .then((blob) => blob.arrayBuffer())
      .then((bytes) => this.ctx.decodeAudioData(bytes))
      .catch((e: unknown) => {
        if (!this.abort.signal.aborted) {
          this.events.onError?.(e instanceof Error ? e : new Error(String(e)));
        }
        return null;
      });
    this.queue.push(job);
    if (!this.playing) void this.pump();
  }

  /** No more sentences are coming; `finished()` resolves once all are spoken. */
  end(): void {
    this.ended = true;
    this.settle();
  }

  finished(): Promise<void> {
    if (this.isIdle()) return Promise.resolve();
    return new Promise((resolve) => this.idleWaiters.push(resolve));
  }

  /** Stop talking now and drop anything queued. */
  stop(): void {
    if (this.closed) return;
    this.closed = true;
    this.abort.abort();
    this.queue = [];
    try {
      this.source?.stop();
    } catch {
      /* already stopped */
    }
    window.cancelAnimationFrame(this.meter);
    this.events.onLevel?.(0);
    void this.ctx.close();
    this.idleWaiters.splice(0).forEach((r) => r());
  }

  private isIdle(): boolean {
    return this.closed || (this.ended && !this.playing && this.queue.length === 0);
  }

  private settle(): void {
    if (this.isIdle()) this.idleWaiters.splice(0).forEach((r) => r());
  }

  private async pump(): Promise<void> {
    this.playing = true;
    if (this.ctx.state === 'suspended') await this.ctx.resume().catch(() => {});
    while (this.queue.length && !this.closed) {
      const buffer = await this.queue[0];
      this.queue.shift();
      if (!buffer || this.closed) continue;
      if (!this.started) {
        this.started = true;
        this.events.onStart?.();
      }
      await this.play(buffer);
    }
    this.playing = false;
    this.events.onLevel?.(0);
    this.settle();
  }

  private play(buffer: AudioBuffer): Promise<void> {
    return new Promise((resolve) => {
      const src = this.ctx.createBufferSource();
      src.buffer = buffer;
      src.connect(this.analyser);
      this.source = src;
      const data = new Uint8Array(this.analyser.fftSize);
      const tick = () => {
        this.analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) {
          const v = (data[i] - 128) / 128;
          sum += v * v;
        }
        this.events.onLevel?.(Math.min(1, Math.sqrt(sum / data.length) * 4));
        this.meter = window.requestAnimationFrame(tick);
      };
      src.onended = () => {
        window.cancelAnimationFrame(this.meter);
        this.source = null;
        resolve();
      };
      src.start();
      tick();
    });
  }
}
