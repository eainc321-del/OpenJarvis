import { useEffect, useRef } from 'react';
import { coreAudio, type CoreState } from './core-state';

/**
 * The animated intelligence core: a slowly turning sphere of light points
 * inside two orbital rings. Each assistant state eases toward its own
 * colour, speed and motion, so changes read as a shift in mood rather
 * than a flash. Drawn with Canvas 2D (no WebGL dependency); it stops
 * animating when the tab is hidden and draws a still frame when the
 * user prefers reduced motion.
 */

interface Params {
  rgb: [number, number, number];
  spin: number; // radians per second
  glow: number; // 0..1 inner glow strength
  pulse: number; // breathing depth
  pulseRate: number; // breaths per second
  jitter: number; // thinking shimmer
  wave: number; // speaking amplitude
  ripple: number; // listening ripples
  ringSpeed: number;
  dim: number; // overall brightness
}

const ICE: [number, number, number] = [128, 220, 232];
const EMERALD: [number, number, number] = [118, 188, 164];
const AMBER: [number, number, number] = [217, 178, 111];
const ROSE: [number, number, number] = [224, 138, 138];

const STATES: Record<CoreState, Params> = {
  idle: { rgb: ICE, spin: 0.12, glow: 0.45, pulse: 0.05, pulseRate: 0.22, jitter: 0, wave: 0, ripple: 0, ringSpeed: 0.25, dim: 0.85 },
  listening: { rgb: ICE, spin: 0.16, glow: 0.65, pulse: 0.06, pulseRate: 0.5, jitter: 0, wave: 0, ripple: 1, ringSpeed: 0.35, dim: 1 },
  thinking: { rgb: [150, 226, 236], spin: 0.55, glow: 0.7, pulse: 0.04, pulseRate: 0.9, jitter: 1, wave: 0, ripple: 0, ringSpeed: 1.4, dim: 1 },
  researching: { rgb: [140, 210, 236], spin: 0.4, glow: 0.7, pulse: 0.05, pulseRate: 0.7, jitter: 0.5, wave: 0, ripple: 0.5, ringSpeed: 1.0, dim: 1 },
  executing: { rgb: [128, 232, 214], spin: 0.75, glow: 0.8, pulse: 0.06, pulseRate: 1.2, jitter: 0.7, wave: 0, ripple: 0, ringSpeed: 1.8, dim: 1 },
  done: { rgb: EMERALD, spin: 0.14, glow: 0.8, pulse: 0.1, pulseRate: 0.3, jitter: 0, wave: 0, ripple: 0.3, ringSpeed: 0.3, dim: 1 },
  offline: { rgb: [120, 132, 140], spin: 0.03, glow: 0.2, pulse: 0.02, pulseRate: 0.1, jitter: 0, wave: 0, ripple: 0, ringSpeed: 0.05, dim: 0.5 },
  speaking: { rgb: EMERALD, spin: 0.22, glow: 0.75, pulse: 0.03, pulseRate: 0.4, jitter: 0, wave: 1, ripple: 0, ringSpeed: 0.5, dim: 1 },
  approval: { rgb: AMBER, spin: 0.08, glow: 0.6, pulse: 0.09, pulseRate: 0.35, jitter: 0, wave: 0, ripple: 0, ringSpeed: 0.18, dim: 0.95 },
  error: { rgb: ROSE, spin: 0.05, glow: 0.35, pulse: 0.03, pulseRate: 0.15, jitter: 0, wave: 0, ripple: 0, ringSpeed: 0.08, dim: 0.7 },
};

function fibonacciSphere(n: number): [number, number, number][] {
  const pts: [number, number, number][] = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / (n - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const theta = golden * i;
    pts.push([Math.cos(theta) * r, y, Math.sin(theta) * r]);
  }
  return pts;
}

const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

function blend(cur: Params, target: Params, t: number): Params {
  return {
    rgb: [
      lerp(cur.rgb[0], target.rgb[0], t),
      lerp(cur.rgb[1], target.rgb[1], t),
      lerp(cur.rgb[2], target.rgb[2], t),
    ],
    spin: lerp(cur.spin, target.spin, t),
    glow: lerp(cur.glow, target.glow, t),
    pulse: lerp(cur.pulse, target.pulse, t),
    pulseRate: lerp(cur.pulseRate, target.pulseRate, t),
    jitter: lerp(cur.jitter, target.jitter, t),
    wave: lerp(cur.wave, target.wave, t),
    ripple: lerp(cur.ripple, target.ripple, t),
    ringSpeed: lerp(cur.ringSpeed, target.ringSpeed, t),
    dim: lerp(cur.dim, target.dim, t),
  };
}

const rgba = (c: [number, number, number], a: number) =>
  `rgba(${c[0] | 0}, ${c[1] | 0}, ${c[2] | 0}, ${Math.max(0, Math.min(1, a))})`;

export interface IntelligenceCoreProps {
  state: CoreState;
  /** Rendered size in CSS pixels (square). */
  size: number;
  /** Fewer points and no rings, for small placements such as the rail. */
  compact?: boolean;
  className?: string;
}

export function IntelligenceCore({ state, size, compact = false, className }: IntelligenceCoreProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const targetRef = useRef<Params>(STATES[state]);
  const drawStillRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    targetRef.current = STATES[state];
    drawStillRef.current?.();
  }, [state]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    const count = compact ? 90 : Math.round(Math.min(720, Math.max(220, size * 1.6)));
    const points = fibonacciSphere(count);
    const seeds = points.map((_, i) => Math.sin(i * 12.9898) * 43758.5453 % 1);
    let params: Params = { ...targetRef.current, rgb: [...targetRef.current.rgb] };
    let rotation = 0;
    let ringPhase = 0;
    let last = performance.now();
    let raf = 0;
    let time = 0;
    let audioLevel = 0;

    const cx = size / 2;
    const cy = size / 2;
    const radius = size * (compact ? 0.36 : 0.27);

    const draw = (dt: number) => {
      params = blend(params, targetRef.current, reduceMotion ? 1 : Math.min(1, dt * 2.2));
      time += dt;
      rotation += params.spin * dt;
      ringPhase += params.ringSpeed * dt;
      const p = params;
      // Real audio drives the motion when there is any (voice conversation).
      audioLevel += ((coreAudio.active ? coreAudio.level : 0) - audioLevel) * Math.min(1, dt * 14);
      const audio = coreAudio.active ? audioLevel : -1;
      const breath =
        1 +
        Math.sin(time * Math.PI * 2 * p.pulseRate) * p.pulse +
        (audio > 0 ? audio * 0.05 * (p.ripple + p.wave) : 0);
      const r = radius * breath;

      ctx.clearRect(0, 0, size, size);

      // Inner glow
      const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, r * 1.9);
      glow.addColorStop(0, rgba(p.rgb, 0.26 * p.glow * p.dim));
      glow.addColorStop(0.45, rgba(p.rgb, 0.08 * p.glow * p.dim));
      glow.addColorStop(1, rgba(p.rgb, 0));
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, r * 1.9, 0, Math.PI * 2);
      ctx.fill();

      // Listening ripples
      if (p.ripple > 0.01 && !compact) {
        for (let k = 0; k < 3; k++) {
          const t = ((time * 0.45 + k / 3) % 1);
          const loud = audio > 0 ? 1 + audio * 1.6 : 1;
          ctx.strokeStyle = rgba(p.rgb, Math.min(0.6, (1 - t) * 0.28 * p.ripple * loud));
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.arc(cx, cy, r * (1.05 + t * 0.85), 0, Math.PI * 2);
          ctx.stroke();
        }
      }

      // Outer dial ticks
      if (!compact) {
        const tickR = radius * 1.72;
        const ticks = 96;
        for (let i = 0; i < ticks; i++) {
          const a = (i / ticks) * Math.PI * 2 - ringPhase * 0.08;
          const major = i % 8 === 0;
          const len = major ? 7 : 3;
          ctx.strokeStyle = rgba(p.rgb, (major ? 0.32 : 0.14) * p.dim);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(cx + Math.cos(a) * tickR, cy + Math.sin(a) * tickR);
          ctx.lineTo(cx + Math.cos(a) * (tickR + len), cy + Math.sin(a) * (tickR + len));
          ctx.stroke();
        }
      }

      // Orbital rings (back halves are drawn with the sphere for depth)
      const rings = compact
        ? []
        : [
            { tilt: 0.32, rot: 0.5, scale: 1.42, speed: 1 },
            { tilt: 0.18, rot: -0.75, scale: 1.58, speed: -0.7 },
          ];
      const drawRing = (ring: (typeof rings)[number], front: boolean) => {
        const rx = r * ring.scale;
        const ry = rx * ring.tilt;
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(ring.rot);
        ctx.strokeStyle = rgba(p.rgb, (front ? 0.34 : 0.12) * p.dim);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.ellipse(0, 0, rx, ry, 0, front ? 0 : Math.PI, front ? Math.PI : Math.PI * 2);
        ctx.stroke();
        // Travelling bead
        const a = ringPhase * ring.speed;
        const by = Math.sin(a) * ry;
        if ((by > 0) === front) {
          const bx = Math.cos(a) * rx;
          ctx.fillStyle = rgba(p.rgb, 0.9 * p.dim);
          ctx.beginPath();
          ctx.arc(bx, by, 2, 0, Math.PI * 2);
          ctx.fill();
          const halo = ctx.createRadialGradient(bx, by, 0, bx, by, 10);
          halo.addColorStop(0, rgba(p.rgb, 0.35 * p.dim));
          halo.addColorStop(1, rgba(p.rgb, 0));
          ctx.fillStyle = halo;
          ctx.beginPath();
          ctx.arc(bx, by, 10, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      };
      rings.forEach((ring) => drawRing(ring, false));

      // Sphere points
      const cosY = Math.cos(rotation);
      const sinY = Math.sin(rotation);
      const tiltX = 0.38;
      const cosX = Math.cos(tiltX);
      const sinX = Math.sin(tiltX);
      for (let i = 0; i < points.length; i++) {
        const [x0, y0, z0] = points[i];
        let x = x0 * cosY - z0 * sinY;
        let z = x0 * sinY + z0 * cosY;
        let y = y0 * cosX - z * sinX;
        z = y0 * sinX + z * cosX;

        let scale = 1;
        if (p.wave > 0.01) {
          const lat = Math.asin(y0);
          const amp = audio >= 0 ? 0.15 + audio * 1.4 : 0.6 + 0.4 * Math.sin(time * 2.3);
          scale += p.wave * 0.09 * Math.sin(lat * 5 + time * 6) * amp;
        }
        if (p.jitter > 0.01) {
          scale += p.jitter * 0.045 * Math.sin(time * 7 + seeds[i] * 40);
        }
        x *= scale;
        y *= scale;

        const depth = (z + 1) / 2; // 0 back → 1 front
        const px = cx + x * r;
        const py = cy + y * r;
        const alpha = (0.12 + depth * 0.78) * p.dim;
        const dot = (compact ? 0.7 : 0.55) + depth * (compact ? 0.9 : 1.15);
        ctx.fillStyle = rgba(p.rgb, alpha);
        ctx.beginPath();
        ctx.arc(px, py, dot, 0, Math.PI * 2);
        ctx.fill();
      }

      rings.forEach((ring) => drawRing(ring, true));

      // Bright nucleus
      const nucleus = ctx.createRadialGradient(cx, cy, 0, cx, cy, r * 0.42);
      nucleus.addColorStop(0, rgba([235, 250, 252], 0.55 * p.glow * p.dim));
      nucleus.addColorStop(0.35, rgba(p.rgb, 0.22 * p.glow * p.dim));
      nucleus.addColorStop(1, rgba(p.rgb, 0));
      ctx.fillStyle = nucleus;
      ctx.beginPath();
      ctx.arc(cx, cy, r * 0.42, 0, Math.PI * 2);
      ctx.fill();
    };

    const loop = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      draw(dt);
      raf = requestAnimationFrame(loop);
    };

    const start = () => {
      if (raf || reduceMotion) return;
      last = performance.now();
      raf = requestAnimationFrame(loop);
    };
    const stop = () => {
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
    };

    drawStillRef.current = reduceMotion ? () => draw(0) : null;
    if (reduceMotion) {
      time = 1.3;
      draw(0);
    } else {
      start();
    }

    const onVisibility = () => (document.hidden ? stop() : start());
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      stop();
      document.removeEventListener('visibilitychange', onVisibility);
      drawStillRef.current = null;
    };
  }, [size, compact]);

  return (
    <canvas
      ref={canvasRef}
      className={className}
      style={{ width: size, height: size, display: 'block' }}
      role="img"
      aria-label={`Assistant status: ${state}`}
    />
  );
}
