// jarvis-os: price history as candles (or a line), with the 50- and 200-day
// averages, past turning points, and RSI and MACD in their own panes below.
// One crosshair runs through all three; a table view holds every number.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import type { Technicals } from '../modules/api';
import { niceTicks, priceText } from './format';

/** Colours checked with the dataviz validator against the panel (#111920).
 * Rising and falling candles also differ by fill (hollow vs solid). */
export const C = {
  up: '#3FB08F',
  down: '#E5705C',
  price: '#DCE9EF',
  sma50: '#4FC3D9',
  sma200: '#D9A040',
  signal: '#A9B8E6',
  grid: 'rgba(128,220,232,0.08)',
  axis: 'rgba(220,233,239,0.55)',
  level: 'rgba(220,233,239,0.38)',
};

const PRICE_H = 260;
const RSI_H = 84;
const MACD_H = 92;
const GAP = 26;
const RIGHT = 64;
const LEFT = 6;
const TOP = 10;
const AXIS_H = 20;

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(800);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, Math.floor(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, w };
}

type Pt = number | null;

function path(xs: (i: number) => number, ys: (v: number) => number, vals: Pt[]): string {
  let d = '';
  let pen = false;
  vals.forEach((v, i) => {
    if (v === null || v === undefined || Number.isNaN(v)) {
      pen = false;
      return;
    }
    d += `${pen ? 'L' : 'M'}${xs(i).toFixed(1)},${ys(v).toFixed(1)}`;
    pen = true;
  });
  return d;
}

function lastIndex(vals: Pt[]): number {
  for (let i = vals.length - 1; i >= 0; i -= 1) if (vals[i] !== null && vals[i] !== undefined) return i;
  return -1;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function PriceChart({ t, bars }: { t: Technicals; bars: number }) {
  const { ref, w } = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const s = t.series;
  const n = s.dates.length;
  const from = Math.max(0, n - bars);
  const v = useMemo(() => {
    const cut = <T,>(a: T[]) => a.slice(from);
    return {
      dates: cut(s.dates),
      open: cut(s.open),
      high: cut(s.high),
      low: cut(s.low),
      close: cut(s.close),
      sma50: cut(s.sma50),
      sma200: cut(s.sma200),
      rsi: cut(s.rsi),
      macd: cut(s.macd),
      signal: cut(s.macd_signal),
      hist: cut(s.macd_hist),
    };
  }, [s, from]);
  const m = v.dates.length;
  const plotW = w - LEFT - RIGHT;
  const step = plotW / Math.max(1, m);
  const candles = t.has_ohlc && step >= 3;
  const x = (i: number) => LEFT + step * (i + 0.5);

  // price pane
  const lows = candles ? v.low : v.close;
  const highs = candles ? v.high : v.close;
  const all = [...(lows as Pt[]), ...(highs as Pt[]), ...v.sma50, ...v.sma200].filter((p): p is number => p !== null && p !== undefined);
  let lo = Math.min(...all);
  let hi = Math.max(...all);
  const pad = (hi - lo) * 0.06 || Math.abs(hi) * 0.02 || 1;
  lo -= pad;
  hi += pad;
  const py = (p: number) => TOP + PRICE_H - ((p - lo) / (hi - lo)) * PRICE_H;
  const pTicks = niceTicks(lo, hi, 5);

  // rsi pane
  const rTop = TOP + PRICE_H + AXIS_H + GAP;
  const ry = (p: number) => rTop + RSI_H - (p / 100) * RSI_H;

  // macd pane
  const mTop = rTop + RSI_H + GAP;
  const mv = [...v.macd, ...v.signal, ...v.hist].filter((p): p is number => p !== null && p !== undefined);
  const mAbs = Math.max(1e-9, ...mv.map(Math.abs)) * 1.1;
  const my = (p: number) => mTop + MACD_H / 2 - (p / mAbs) * (MACD_H / 2);
  const H = mTop + MACD_H + 8;

  // month ticks
  const xTicks: { i: number; label: string }[] = [];
  let lastKey = '';
  const every = m > 600 ? 12 : m > 300 ? 3 : m > 130 ? 2 : 1;
  v.dates.forEach((d, i) => {
    const [yy, mm] = d.split('-').map(Number);
    const key = `${yy}-${mm}`;
    if (key !== lastKey) {
      lastKey = key;
      if (i > 2 && (mm - 1) % every === 0) xTicks.push({ i, label: mm === 1 || every === 12 ? String(yy) : MONTHS[mm - 1] });
    }
  });

  const levels = [
    ...t.summary.support.map((l) => ({ ...l, kind: 'Support' })),
    ...t.summary.resistance.map((l) => ({ ...l, kind: 'Resistance' })),
  ]
    .filter((l) => l.price > lo && l.price < hi)
    .sort((a, b) => b.price - a.price);
  let lastY = -Infinity;
  const labelled = levels.map((l) => {
    const y = py(l.price);
    const show = y - lastY >= 14;
    if (show) lastY = y;
    return { ...l, show };
  });

  const pick = (e: PointerEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const i = Math.floor((e.clientX - box.left - LEFT) / step);
    setHover(Math.max(0, Math.min(m - 1, i)));
  };
  const keys = (e: KeyboardEvent<SVGSVGElement>) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const d = e.key === 'ArrowLeft' ? -1 : 1;
      setHover((h) => Math.max(0, Math.min(m - 1, (h ?? m - 1) + d * (e.shiftKey ? 10 : 1))));
    } else if (e.key === 'Escape') setHover(null);
  };

  const end = (vals: Pt[], label: string, color: string) => {
    const i = lastIndex(vals);
    if (i < 0) return null;
    return { y: py(vals[i] as number), label, color };
  };
  // direct labels for the averages at the right edge, nudged apart
  const tags = [end(v.sma50, '50-day', C.sma50), end(v.sma200, '200-day', C.sma200)].filter(Boolean) as { y: number; label: string; color: string }[];
  if (tags.length === 2 && Math.abs(tags[0].y - tags[1].y) < 13) {
    const mid = (tags[0].y + tags[1].y) / 2;
    const up = tags[0].y <= tags[1].y ? 0 : 1;
    tags[up].y = mid - 7;
    tags[1 - up].y = mid + 7;
  }

  const h = hover;
  const tipLeft = h !== null ? Math.min(Math.max(x(h) + 12, 0), w - 200) : 0;
  const flip = h !== null && x(h) > w - 230;

  return (
    <div ref={ref} className="relative w-full select-none">
      <ChartLegend candles={candles} />
      <div className="relative mt-2">
      <svg
        width={w}
        height={H}
        role="img"
        aria-label={`${t.name}: ${m} days of prices with 50- and 200-day averages, RSI and MACD. Use left and right arrows to read each day.`}
        tabIndex={0}
        onKeyDown={keys}
        onBlur={() => setHover(null)}
        style={{ outline: 'none', display: 'block' }}
      >
        {/* price grid and axis */}
        {pTicks.map((p) => (
          <g key={`p${p}`}>
            <line x1={LEFT} x2={LEFT + plotW} y1={py(p)} y2={py(p)} stroke={C.grid} />
            {tags.every((tg) => Math.abs(tg.y - py(p)) > 12) && (
              <text x={LEFT + plotW + 8} y={py(p) + 4} fontSize={11} fill={C.axis} className="jos-mono">{priceText(p)}</text>
            )}
          </g>
        ))}
        {xTicks.map((tk) => (
          <text key={`x${tk.i}`} x={x(tk.i)} y={TOP + PRICE_H + 15} fontSize={11} fill={C.axis} textAnchor="middle">{tk.label}</text>
        ))}

        {/* past turning points */}
        {labelled.map((l) => (
          <g key={`${l.kind}${l.price}`}>
            <line x1={LEFT} x2={LEFT + plotW} y1={py(l.price)} y2={py(l.price)} stroke={C.level} strokeDasharray="3 4" />
            {l.show && (
              <text x={LEFT + 4} y={py(l.price) - 4} fontSize={10} fill={C.axis} stroke="#111920" strokeWidth={3} paintOrder="stroke">
                {l.kind} {priceText(l.price)}
              </text>
            )}
          </g>
        ))}

        {/* prices */}
        {candles ? (
          v.dates.map((_, i) => {
            const o = v.open[i];
            const c = v.close[i];
            const hiV = v.high[i];
            const loV = v.low[i];
            if (o === null || hiV === null || loV === null) return null;
            const rising = c >= o;
            const col = rising ? C.up : C.down;
            const bw = Math.max(1.5, Math.min(9, step * 0.62));
            const top = py(Math.max(o, c));
            const bh = Math.max(1, Math.abs(py(o) - py(c)));
            return (
              <g key={i}>
                <line x1={x(i)} x2={x(i)} y1={py(hiV)} y2={py(loV)} stroke={col} strokeWidth={1} />
                <rect x={x(i) - bw / 2} y={top} width={bw} height={bh} rx={1} fill={rising ? '#111920' : col} stroke={col} strokeWidth={1} />
              </g>
            );
          })
        ) : (
          <path d={path(x, py, v.close)} fill="none" stroke={C.price} strokeWidth={2} strokeLinejoin="round" />
        )}
        <path d={path(x, py, v.sma50)} fill="none" stroke={C.sma50} strokeWidth={2} strokeLinejoin="round" />
        <path d={path(x, py, v.sma200)} fill="none" stroke={C.sma200} strokeWidth={2} strokeLinejoin="round" />
        {tags.map((tg) => (
          <g key={tg.label}>
            <line x1={LEFT + plotW + 2} x2={LEFT + plotW + 7} y1={tg.y} y2={tg.y} stroke={tg.color} strokeWidth={2} />
          </g>
        ))}

        {/* RSI */}
        <text x={LEFT} y={rTop - 8} fontSize={11} fill={C.axis}>RSI 14</text>
        <rect x={LEFT} y={ry(70)} width={plotW} height={ry(30) - ry(70)} fill="rgba(128,220,232,0.035)" />
        {[30, 50, 70].map((p) => (
          <g key={`r${p}`}>
            <line x1={LEFT} x2={LEFT + plotW} y1={ry(p)} y2={ry(p)} stroke={p === 50 ? C.grid : C.level} strokeDasharray={p === 50 ? undefined : '3 4'} />
            <text x={LEFT + plotW + 8} y={ry(p) + 4} fontSize={11} fill={C.axis} className="jos-mono">{p}</text>
          </g>
        ))}
        <path d={path(x, ry, v.rsi)} fill="none" stroke={C.price} strokeWidth={1.5} strokeLinejoin="round" />

        {/* MACD */}
        <text x={LEFT} y={mTop - 8} fontSize={11} fill={C.axis}>MACD 12, 26, 9</text>
        <line x1={LEFT} x2={LEFT + plotW} y1={my(0)} y2={my(0)} stroke={C.level} />
        <text x={LEFT + plotW + 8} y={my(0) + 4} fontSize={11} fill={C.axis} className="jos-mono">0</text>
        {v.hist.map((p, i) => {
          if (p === null || p === undefined) return null;
          const bw = Math.max(1, step * 0.62);
          return <rect key={`h${i}`} x={x(i) - bw / 2} y={Math.min(my(0), my(p))} width={bw} height={Math.max(0.5, Math.abs(my(p) - my(0)))} fill={p >= 0 ? C.up : C.down} opacity={0.45} />;
        })}
        <path d={path(x, my, v.macd)} fill="none" stroke={C.price} strokeWidth={1.5} />
        <path d={path(x, my, v.signal)} fill="none" stroke={C.signal} strokeWidth={1.5} />

        {/* crosshair */}
        {h !== null && (
          <g pointerEvents="none">
            <line x1={x(h)} x2={x(h)} y1={TOP} y2={H - 8} stroke="rgba(220,233,239,0.35)" />
            <circle cx={x(h)} cy={py(v.close[h])} r={4} fill={C.price} stroke="#111920" strokeWidth={2} />
          </g>
        )}
        <rect
          x={0}
          y={0}
          width={w}
          height={H}
          fill="transparent"
          onPointerMove={pick}
          onPointerDown={pick}
          onPointerLeave={() => setHover(null)}
        />
      </svg>

      {/* direct labels sit in HTML so they use the text ink */}
      {tags.map((tg) => (
        <span key={tg.label} className="absolute text-[10px] pointer-events-none jos-mono" style={{ left: LEFT + plotW + 9, top: tg.y - 7, color: 'var(--color-text-secondary)', background: 'var(--color-surface)' }}>
          {tg.label}
        </span>
      ))}

      {h !== null && (
        <div
          className="absolute z-10 pointer-events-none rounded-lg px-3 py-2 text-[12px] grid gap-0.5"
          style={{
            left: flip ? undefined : tipLeft,
            right: flip ? w - x(h) + 12 : undefined,
            top: TOP + 4,
            minWidth: 170,
            background: 'var(--color-bg-tertiary)',
            border: '1px solid var(--color-border)',
            boxShadow: '0 8px 24px rgba(0,0,0,0.35)',
          }}
          role="status"
        >
          <div style={{ color: 'var(--color-text-tertiary)' }}>{v.dates[h]}</div>
          {candles && v.open[h] !== null ? (
            <>
              <Row k="Open" v={priceText(v.open[h] as number)} />
              <Row k="High" v={priceText(v.high[h] as number)} />
              <Row k="Low" v={priceText(v.low[h] as number)} />
              <Row k="Close" v={priceText(v.close[h])} color={v.close[h] >= (v.open[h] as number) ? C.up : C.down} />
            </>
          ) : (
            <Row k="Close" v={priceText(v.close[h])} color={C.price} />
          )}
          <Row k="50-day avg" v={v.sma50[h] === null ? '—' : priceText(v.sma50[h] as number)} color={C.sma50} />
          <Row k="200-day avg" v={v.sma200[h] === null ? '—' : priceText(v.sma200[h] as number)} color={C.sma200} />
          <Row k="RSI" v={v.rsi[h] === null ? '—' : (v.rsi[h] as number).toFixed(1)} color={C.price} />
          <Row k="MACD" v={v.macd[h] === null ? '—' : (v.macd[h] as number).toFixed(3)} color={C.price} />
          <Row k="Signal" v={v.signal[h] === null ? '—' : (v.signal[h] as number).toFixed(3)} color={C.signal} />
        </div>
      )}
      </div>
    </div>
  );
}

function Row({ k, v, color }: { k: string; v: string; color?: string }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--color-text-tertiary)' }}>
        {color && <span style={{ width: 10, height: 2, background: color, display: 'inline-block', borderRadius: 1 }} />}
        {k}
      </span>
      <strong className="jos-mono font-medium" style={{ color: 'var(--color-text)' }}>{v}</strong>
    </div>
  );
}

/** The legend: one row above the chart, mirroring each mark. */
export function ChartLegend({ candles }: { candles: boolean }) {
  const item = (mark: React.ReactNode, label: string) => (
    <span className="inline-flex items-center gap-1.5">{mark}{label}</span>
  );
  const ln = (c: string, dash = false) => (
    <svg width={16} height={8} aria-hidden><line x1={0} x2={16} y1={4} y2={4} stroke={c} strokeWidth={2} strokeDasharray={dash ? '3 3' : undefined} /></svg>
  );
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>
      {candles ? (
        <>
          {item(<svg width={10} height={12} aria-hidden><rect x={1.5} y={1.5} width={7} height={9} rx={1} fill="none" stroke={C.up} /></svg>, 'Closed higher (hollow)')}
          {item(<svg width={10} height={12} aria-hidden><rect x={1.5} y={1.5} width={7} height={9} rx={1} fill={C.down} stroke={C.down} /></svg>, 'Closed lower (solid)')}
        </>
      ) : (
        item(ln(C.price), 'Closing price')
      )}
      {item(ln(C.sma50), '50-day average')}
      {item(ln(C.sma200), '200-day average')}
      {item(ln(C.level, true), 'Past turning points')}
      {item(ln(C.signal), 'MACD signal')}
    </div>
  );
}
