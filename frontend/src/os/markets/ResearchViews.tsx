// jarvis-os: the research tabs for one symbol: chart and indicators, company
// accounts from SEC filings, the Sharia screen, and the written report.
import { useEffect, useState } from 'react';
import { AlertTriangle, Check, CircleHelp, ExternalLink, FileText, Info, Minus, RefreshCw, X } from 'lucide-react';
import { modulesApi, type Fundamentals, type Report, type Screen, type Technicals } from '../modules/api';
import { Segmented } from '../ui/form';
import { Empty, errorText } from '../ui/page';
import { PriceChart } from './PriceChart';
import { RANGES, big, pct, priceText, rangeFor, type RangeId } from './format';

const muted = { color: 'var(--color-text-tertiary)' };
const soft = { color: 'var(--color-text-secondary)' };
const ink = { color: 'var(--color-text)' };
const line = { borderTop: '1px solid var(--color-border-subtle)' };

function Loading({ what }: { what: string }) {
  return <Empty>Loading {what}…</Empty>;
}

function Problem({ text }: { text: string }) {
  return <p className="text-[14px]" role="alert" style={{ color: 'var(--color-error)' }}>{text}</p>;
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="py-2" style={line}>
      <div className="text-[12px]" style={muted}>{label}</div>
      <div className="jos-mono text-[15px]" style={ink}>{value}</div>
      {sub && <div className="text-[12px]" style={soft}>{sub}</div>}
    </div>
  );
}

// -- chart and indicators ----------

export function ChartView({ symbol, kind }: { symbol: string; kind: string }) {
  const [range, setRange] = useState<RangeId>('1y');
  const [t, setT] = useState<Technicals | null>(null);
  const [error, setError] = useState('');
  const [table, setTable] = useState(false);
  const [busy, setBusy] = useState(false);
  const { bars, fetch } = rangeFor(range, kind);

  useEffect(() => {
    setBusy(true);
    setError('');
    modulesApi
      .technicals(symbol, fetch)
      .then(setT)
      .catch((e) => setError(errorText(e)))
      .finally(() => setBusy(false));
  }, [symbol, fetch]);

  const ranges = RANGES.filter((r) => kind !== 'crypto' || r.crypto).map((r) => ({ id: r.id as RangeId, label: r.label }));
  if (error && !t) return <Problem text={error} />;
  if (!t) return <Loading what="price history" />;
  const s = t.summary;
  const candles = t.has_ohlc && bars <= 260;
  const n = t.series.dates.length;
  const from = Math.max(0, n - bars);
  const zone: Record<string, string> = { high: 'above 70: has risen fast lately', low: 'below 30: has fallen fast lately', middle: 'between 30 and 70' };

  return (
    <div style={{ opacity: busy ? 0.55 : 1, transition: 'opacity 150ms' }}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented<RangeId> value={range} options={ranges} onChange={setRange} />
        <div className="flex items-center gap-2 text-[12px]" style={muted}>
          {t.tracks && <span>Fund that tracks {t.tracks} · </span>}
          <span>{t.source} · up to {t.as_of}</span>
          <button type="button" className="jos-btn h-8" onClick={() => setTable(!table)} aria-pressed={table}>{table ? 'Chart' : 'Table'}</button>
        </div>
      </div>
      {error && <Problem text={error} />}
      <div className="mt-3 grid gap-5 xl:grid-cols-[1fr_250px]">
        <div className="min-w-0">
          <div className="mt-2">
            {table ? (
              <div className="max-h-[440px] overflow-auto">
                <table className="w-full text-[13px] jos-mono">
                  <thead className="sticky top-0" style={{ background: 'var(--color-surface)' }}>
                    <tr className="text-right" style={muted}>
                      <th className="font-normal text-left py-1.5">Date</th>
                      {t.has_ohlc && <><th className="font-normal">Open</th><th className="font-normal">High</th><th className="font-normal">Low</th></>}
                      <th className="font-normal">Close</th>
                      <th className="font-normal">50-day</th>
                      <th className="font-normal">200-day</th>
                      <th className="font-normal">RSI</th>
                      <th className="font-normal">MACD</th>
                    </tr>
                  </thead>
                  <tbody>
                    {t.series.dates.slice(from).map((d, j) => {
                      const i = from + j;
                      const f = (x: number | null) => (x === null ? '—' : priceText(x));
                      return (
                        <tr key={d} className="text-right" style={{ ...line, ...ink }}>
                          <td className="text-left py-1">{d}</td>
                          {t.has_ohlc && <><td>{f(t.series.open[i])}</td><td>{f(t.series.high[i])}</td><td>{f(t.series.low[i])}</td></>}
                          <td>{f(t.series.close[i])}</td>
                          <td>{f(t.series.sma50[i])}</td>
                          <td>{f(t.series.sma200[i])}</td>
                          <td>{t.series.rsi[i] === null ? '—' : (t.series.rsi[i] as number).toFixed(1)}</td>
                          <td>{t.series.macd[i] === null ? '—' : (t.series.macd[i] as number).toFixed(3)}</td>
                        </tr>
                      );
                    }).reverse()}
                  </tbody>
                </table>
              </div>
            ) : (
              <PriceChart t={{ ...t, has_ohlc: candles }} bars={bars} />
            )}
          </div>
        </div>
        <div className="grid content-start">
          <Stat label="Last close" value={s.price === null ? '—' : priceText(s.price)} sub={`1 month ${pct(s.change_1m)} · 3 months ${pct(s.change_3m)}`} />
          <Stat label="Over 1 year" value={pct(s.change_1y)} sub={`Range ${s.low_1y === null ? '—' : priceText(s.low_1y)} to ${s.high_1y === null ? '—' : priceText(s.high_1y)}`} />
          <Stat
            label="Averages"
            value={s.above_sma200 === null ? '—' : s.above_sma200 ? 'Above its 200-day' : 'Below its 200-day'}
            sub={s.golden_cross === null ? '50-day: not enough history' : s.golden_cross ? '50-day is above the 200-day' : '50-day is below the 200-day'}
          />
          <Stat label="RSI 14" value={s.rsi14 === null ? '—' : s.rsi14.toFixed(1)} sub={s.rsi_zone ? zone[s.rsi_zone] ?? s.rsi_zone : undefined} />
          <Stat label="MACD" value={s.macd_above_signal === null ? '—' : s.macd_above_signal ? 'Above its signal line' : 'Below its signal line'} />
          <Stat label="How much it swings (30 days, yearly)" value={pct(s.volatility30, false)} sub={s.atr14 === null ? undefined : `Typical daily range ${priceText(s.atr14)}`} />
          <Stat label="Largest fall in the last year" value={pct(s.max_drawdown_1y)} />
          <div className="py-2" style={line}>
            <div className="text-[12px]" style={muted}>Past turning points</div>
            {s.resistance.length + s.support.length === 0 ? (
              <div className="text-[13px]" style={soft}>None clear enough.</div>
            ) : (
              <ul className="text-[13px] jos-mono" style={ink}>
                {[...s.resistance].reverse().map((l) => <li key={`r${l.price}`}>{priceText(l.price)} <span style={muted}>resistance · {l.touches}×</span></li>)}
                {s.support.map((l) => <li key={`s${l.price}`}>{priceText(l.price)} <span style={muted}>support · {l.touches}×</span></li>)}
              </ul>
            )}
          </div>
        </div>
      </div>
      <p className="mt-3 text-[12px] inline-flex items-center gap-1.5" style={muted}><Info size={12} /> {t.note} Levels are prices where it turned before; they can break.</p>
    </div>
  );
}

// -- company accounts ----------

const ROWS: [string, string][] = [
  ['revenue', 'Revenue'],
  ['operating_income', 'Operating income'],
  ['net_income', 'Net income'],
  ['eps_diluted', 'Earnings per share'],
  ['operating_cash_flow', 'Cash from operations'],
  ['capex', 'Spent on equipment'],
  ['free_cash_flow', 'Free cash flow'],
];

export function CompanyView({ symbol }: { symbol: string }) {
  const [f, setF] = useState<Fundamentals | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    setF(null);
    setError('');
    modulesApi.fundamentals(symbol).then(setF).catch((e) => setError(errorText(e)));
  }, [symbol]);
  if (error) return <Problem text={error} />;
  if (!f) return <Loading what="company filings" />;
  if (!f.available) return <Empty>{f.message}</Empty>;
  const years = f.years;
  const b = f.balance;
  return (
    <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
      <div className="min-w-0">
        <div className="text-[14px]" style={soft}>
          {f.company.name} · {f.company.industry} {f.company.sic && <span style={muted}>(SIC {f.company.sic})</span>}
        </div>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-right" style={muted}>
                <th className="font-normal text-left py-1.5">Year to</th>
                {years.map((y) => <th key={y.year_end} className="font-normal jos-mono">{y.year_end}</th>)}
              </tr>
            </thead>
            <tbody>
              {ROWS.map(([k, label]) => (
                <tr key={k} className="text-right" style={line}>
                  <td className="text-left py-1.5" style={soft}>{label}</td>
                  {years.map((y) => {
                    const val = y[k as keyof typeof y] as number | null | undefined;
                    return <td key={y.year_end} className="jos-mono" style={ink}>{k === 'eps_diluted' ? (val === null || val === undefined ? '—' : `$${val.toFixed(2)}`) : big(val)}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[12px]" style={muted}>From the yearly reports (10-K) the company filed with the SEC. Fetched {f.fetched.replace('T', ' ')}.</p>
        <div className="mt-4 grid grid-cols-2 sm:grid-cols-3 gap-x-6">
          {Object.entries(f.ratios).map(([k, v]) => (
            <Stat key={k} label={k.replace(/ %$/, '')} value={v === null ? '—' : k.endsWith('%') ? `${v.toFixed(1)}%` : v.toFixed(2)} />
          ))}
          <Stat label="Market value" value={big(f.market_cap)} sub={f.price === null ? undefined : `at ${priceText(f.price)} a share`} />
        </div>
      </div>
      <div className="min-w-0 grid gap-4 content-start">
        <div>
          <div className="jos-label">Latest balance sheet</div>
          <dl className="mt-1">
            {[
              ['assets', 'Total assets'],
              ['cash', 'Cash'],
              ['short_investments', 'Short-term investments'],
              ['receivables', 'Owed by customers'],
              ['debt', 'Debt'],
              ['equity', "Shareholders' equity"],
            ].map(([k, label]) => (
              <div key={k} className="flex justify-between py-1.5 text-[13px]" style={line}>
                <dt style={soft}>{label}</dt>
                <dd className="jos-mono" style={ink}>{big(b[k] as number | null)}</dd>
              </div>
            ))}
          </dl>
          {b.sources?.assets && <p className="mt-1 text-[12px]" style={muted}>{b.sources.assets.form} for the period to {b.sources.assets.end}, filed {b.sources.assets.filed}.</p>}
        </div>
        <div>
          <div className="jos-label">Recent filings</div>
          <ul className="mt-1">
            {f.filings.map((fl) => (
              <li key={fl.url} className="py-1.5 text-[13px] flex items-center gap-2" style={line}>
                <FileText size={13} style={muted} />
                <a href={fl.url} target="_blank" rel="noreferrer" className="hover:underline" style={ink}>{fl.form}</a>
                <span className="jos-mono" style={muted}>{fl.filed}</span>
                {fl.items && <span className="truncate" style={muted}>items {fl.items}</span>}
                <ExternalLink size={11} style={muted} className="ml-auto shrink-0" />
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

// -- Sharia screen ----------

const RESULT = {
  pass: { icon: Check, color: 'var(--color-success)', text: 'Pass' },
  fail: { icon: X, color: 'var(--color-error)', text: 'Fail' },
  "can't tell": { icon: CircleHelp, color: 'var(--color-warning)', text: "Can't tell" },
  'not used': { icon: Minus, color: 'var(--color-text-tertiary)', text: 'Not used' },
  'not screened': { icon: Minus, color: 'var(--color-text-tertiary)', text: 'Not screened' },
} as const;

export function ResultBadge({ r }: { r: keyof typeof RESULT }) {
  const x = RESULT[r] ?? RESULT["can't tell"];
  const Icon = x.icon;
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[12px] whitespace-nowrap" style={{ border: `1px solid ${x.color}`, color: x.color }}>
      <Icon size={12} /> {x.text}
    </span>
  );
}

export function ScreenView({ symbol, onSettings }: { symbol: string; onSettings: () => void }) {
  const [s, setS] = useState<Screen | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    setS(null);
    setError('');
    modulesApi.screen(symbol).then(setS).catch((e) => setError(errorText(e)));
  }, [symbol]);
  if (error) return <Problem text={error} />;
  if (!s) return <Loading what="the screen" />;
  const base = s.settings.divide_by === 'market_cap' ? 'market value' : 'total assets';
  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[15px]" style={ink}>Overall</span>
        <ResultBadge r={s.overall} />
        <span className="text-[13px]" style={muted}>
          Standard: {s.settings.standard.toUpperCase()} · ratios use {base}
          {s.as_of && <> · figures to {s.as_of}</>}
        </span>
        <button type="button" className="jos-btn h-8 ml-auto" onClick={onSettings}>Change criteria</button>
      </div>
      {!s.settings.enabled && (
        <p className="mt-2 text-[13px]" style={soft}>Screening isn't switched on in your settings, so it isn't added to reports. You can still read it here.</p>
      )}
      {s.tests.length > 0 && (
        <table className="mt-3 w-full text-[13px]">
          <thead>
            <tr className="text-left" style={muted}>
              <th className="font-normal py-1.5">Test</th>
              <th className="font-normal">How it's worked out</th>
              <th className="font-normal text-right">Value</th>
              <th className="font-normal text-right">Limit</th>
              <th className="font-normal text-right">Result</th>
            </tr>
          </thead>
          <tbody>
            {s.tests.map((tt) => (
              <tr key={tt.name} style={line}>
                <td className="py-2 pr-3" style={ink}>{tt.name}</td>
                <td className="pr-3" style={soft}>{tt.how}</td>
                <td className="text-right jos-mono" style={ink}>{tt.value === null ? '—' : typeof tt.value === 'number' ? `${tt.value.toFixed(1)}%` : tt.value}</td>
                <td className="text-right jos-mono whitespace-nowrap pl-3" style={muted}>{tt.limit === null ? '—' : `under ${tt.limit}%`}</td>
                <td className="text-right whitespace-nowrap pl-3"><ResultBadge r={tt.result} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="mt-3 text-[12px] inline-flex items-start gap-1.5" style={muted}><Info size={12} className="mt-0.5 shrink-0" /> {s.note}</p>
    </div>
  );
}

// -- the report ----------

function Column({ title, items, color }: { title: string; items: string[]; color: string }) {
  return (
    <div className="rounded-xl p-3" style={{ border: '1px solid var(--color-border)', borderTop: `2px solid ${color}` }}>
      <div className="jos-label">{title}</div>
      {items.length === 0 ? <p className="mt-1 text-[13px]" style={muted}>Nothing in the facts.</p> : (
        <ul className="mt-1 grid gap-1.5 text-[14px] list-disc pl-4" style={soft}>
          {items.map((x) => <li key={x}>{x}</li>)}
        </ul>
      )}
    </div>
  );
}

export function ReportView({ symbol }: { symbol: string }) {
  const [r, setR] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (fresh: boolean) => {
    setBusy(true);
    setError('');
    try {
      setR(await modulesApi.report(symbol, fresh));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    setR(null);
    setError('');
  }, [symbol]);

  if (!r) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="jos-btn jos-btn-primary" disabled={busy} onClick={() => void run(false)}>
          {busy ? 'Gathering facts and writing…' : 'Write a research report'}
        </button>
        <span className="text-[13px]" style={muted}>Alfred gathers prices, filings and news, then writes the case for, the case against, and what's unknown. Every fact keeps its source and date.</span>
        {error && <Problem text={error} />}
      </div>
    );
  }
  const n = r.narrative;
  return (
    <div style={{ opacity: busy ? 0.55 : 1 }}>
      <div className="flex flex-wrap items-center gap-3 text-[13px]" style={muted}>
        <span>Written {r.made.replace('T', ' ')}</span>
        <button type="button" className="jos-btn h-8 ml-auto" disabled={busy} onClick={() => void run(true)}><RefreshCw size={14} /> Write again</button>
      </div>
      {r.message && <p className="mt-2 text-[14px]" style={{ color: 'var(--color-warning)' }}>{r.message}</p>}
      {r.problems.length > 0 && (
        <div className="mt-3 p-3 rounded-xl text-[13px]" role="alert" style={{ border: '1px solid var(--color-warning)', color: 'var(--color-text-secondary)' }}>
          <div className="inline-flex items-center gap-1.5" style={{ color: 'var(--color-warning)' }}><AlertTriangle size={14} /> Check these: the report has numbers that aren't in the facts below.</div>
          <ul className="mt-1 list-disc pl-5">{r.problems.map((p) => <li key={p.text}><span className="jos-mono" style={ink}>{p.text}</span> · {p.why}</li>)}</ul>
        </div>
      )}
      {n && (
        <div className="mt-3 grid gap-3">
          <div>
            <div className="jos-label">In short</div>
            <p className="mt-1 text-[15px]" style={ink}>{n.thesis}</p>
          </div>
          <div className="grid gap-3 md:grid-cols-3">
            <Column title="The case for" items={n.bull} color="var(--color-success)" />
            <Column title="Neither way" items={n.neutral} color="var(--color-text-tertiary)" />
            <Column title="The case against" items={n.bear} color="var(--color-error)" />
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <Column title="Risks" items={n.risks} color="var(--color-warning)" />
            <div className="rounded-xl p-3" style={{ border: '1px solid var(--color-border)' }}>
              <div className="jos-label">What isn't known</div>
              <p className="mt-1 text-[14px]" style={soft}>{n.uncertainty}</p>
              {r.gaps.length > 0 && <ul className="mt-2 text-[13px] list-disc pl-4" style={muted}>{r.gaps.map((g) => <li key={g}>{g}</li>)}</ul>}
            </div>
          </div>
        </div>
      )}
      <details className="mt-4" open={!n}>
        <summary className="cursor-pointer text-[14px]" style={soft}>The {r.facts.length} facts it was written from</summary>
        <div className="mt-2 max-h-[360px] overflow-auto">
          <table className="w-full text-[13px]">
            <thead className="sticky top-0" style={{ background: 'var(--color-surface)' }}>
              <tr className="text-left" style={muted}>
                <th className="font-normal py-1.5">Fact</th>
                <th className="font-normal">Value</th>
                <th className="font-normal">Source</th>
                <th className="font-normal">Date</th>
              </tr>
            </thead>
            <tbody>
              {r.facts.map((f, i) => (
                <tr key={`${f.fact}${i}`} style={line}>
                  <td className="py-1.5 pr-3" style={soft}>{f.fact}</td>
                  <td className="pr-3 jos-mono" style={ink}>{typeof f.value === 'number' ? f.value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(f.value)}</td>
                  <td className="pr-3" style={muted}>{f.source.startsWith('https://') ? <a href={f.source} target="_blank" rel="noreferrer" className="hover:underline">SEC filing</a> : f.source}</td>
                  <td className="jos-mono" style={muted}>{f.date ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="mt-3 text-[12px] inline-flex items-center gap-1.5" style={muted}><Info size={12} /> {r.note} Sources: {r.sources.map((s) => `${s.name}${s.date ? ` (${s.date})` : ''}`).join(', ') || 'none'}.</p>
    </div>
  );
}
