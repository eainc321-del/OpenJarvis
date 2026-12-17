// jarvis-os: the Health page (ADR 0015). The latest glucose with its age and
// trend, time in range, graphs, patterns, training, reports and the owner's
// log. Read-only, not a medical device, and it never gives doses.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight, Droplet, Info, RefreshCw, ShieldCheck, Trash2, Upload } from 'lucide-react';
import { toast } from 'sonner';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  STATE_LABEL,
  bandColor,
  describeLog,
  healthApi,
  type DayGraph,
  type HealthSettings,
  type HealthStatus,
  type LogEntry,
  type NewLog,
  type Now,
  type OverlayGraph,
  type Patterns,
  type Report,
  type Stats,
  type Summary,
  type Training,
} from '../health/api';
import { Row, Segmented, Toggle } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

const muted = { color: 'var(--color-text-tertiary)' };
const soft = { color: 'var(--color-text-secondary)' };
const strong = { color: 'var(--color-text)' };
const line = { borderTop: '1px solid var(--color-border-subtle)' };

const PERIODS = [
  { id: '24h', label: '24 h' },
  { id: '7d', label: '7 days' },
  { id: '14d', label: '14 days' },
  { id: '30d', label: '30 days' },
  { id: '90d', label: '90 days' },
];

const OVERLAY_COLORS = ['#3E5C66', '#4A7380', '#568A99', '#62A1B3', '#6EB8CC', '#7ACFE6', '#80DCE8'];

function clock(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function shortDay(ts: number): string {
  return new Date(ts * 1000).toLocaleDateString([], { weekday: 'short', day: 'numeric' });
}

function isoDay(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function shiftDay(day: string, by: number): string {
  const [y, m, d] = day.split('-').map(Number);
  return isoDay(new Date(y, m - 1, d + by));
}

// -- the disclaimer, on every view ---------------------------------------------

function Disclaimer({ text }: { text: string }) {
  return (
    <div className="mt-5 flex items-start gap-2.5 p-3.5 rounded-xl text-[13.5px]" style={{ border: '1px solid var(--color-border-subtle)', ...soft }} role="note">
      <Info size={16} className="mt-0.5 shrink-0" style={{ color: 'var(--color-accent)' }} />
      <span>{text} ALFRED reads your data; it never changes anything in the Libre app, and never suggests doses.</span>
    </div>
  );
}

// -- connecting ------------------------------------------------------------------

function Setup({ onDone }: { onDone: (s: HealthStatus) => void }) {
  const [how, setHow] = useState<'llu' | 'ns'>('llu');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [region, setRegion] = useState('');
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);

  const connect = async () => {
    setBusy(true);
    try {
      const s = how === 'llu' ? await healthApi.connectLibre(email.trim(), password, region.trim()) : await healthApi.connectNightscout(url.trim(), token.trim());
      setPassword('');
      setToken('');
      toast.success('Glucose connected');
      onDone(s);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="Connect your glucose readings">
      <Segmented value={how} onChange={setHow} options={[{ id: 'llu', label: 'FreeStyle Libre (LibreLinkUp)' }, { id: 'ns', label: 'Nightscout' }]} />
      {how === 'llu' ? (
        <div className="mt-4 space-y-3">
          <ol className="text-[14px] list-decimal pl-5 space-y-1" style={soft}>
            <li>Install the free <b>LibreLinkUp</b> app and make an account with your email (a follower account).</li>
            <li>In your Libre app: <i>Connected apps → LibreLinkUp → Add connection</i>, and invite that email.</li>
            <li>Accept the invitation in LibreLinkUp, then sign in here with the same email and password.</li>
          </ol>
          <p className="text-[13px]" style={muted}>LibreLinkUp is unofficial for this use: Abbott can change or block it. ALFRED asks at most once a minute and only reads. Your password stays in Windows Credential Manager on this PC.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <input className="jos-input" type="email" placeholder="LibreLinkUp email" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="LibreLinkUp email" autoComplete="off" />
            <input className="jos-input" type="password" placeholder="LibreLinkUp password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="LibreLinkUp password" autoComplete="new-password" />
          </div>
          <input className="jos-input w-[220px]" placeholder="Region (optional, e.g. eu)" value={region} onChange={(e) => setRegion(e.target.value)} aria-label="Region" />
        </div>
      ) : (
        <div className="mt-4 space-y-3">
          <p className="text-[14px]" style={soft}>Your own Nightscout site. In Nightscout, open <i>Admin tools</i>, add a subject with the <b>readable</b> role, and copy its access token.</p>
          <input className="jos-input w-full" placeholder="https://your-site.example.com" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Nightscout address" />
          <input className="jos-input w-full" type="password" placeholder="Read-only access token" value={token} onChange={(e) => setToken(e.target.value)} aria-label="Nightscout token" autoComplete="new-password" />
        </div>
      )}
      <div className="mt-4">
        <button type="button" className="jos-btn jos-btn-primary" disabled={busy || (how === 'llu' ? !email || !password : !url)} onClick={() => void connect()}>
          {busy ? 'Connecting…' : 'Connect'}
        </button>
      </div>
    </Panel>
  );
}

function ImportCsv({ onDone }: { onDone: () => void }) {
  const [order, setOrder] = useState('');
  const [busy, setBusy] = useState(false);
  const [needOrder, setNeedOrder] = useState(false);

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    try {
      const text = await file.text();
      const r = await healthApi.importCsv(text, order);
      toast.success(`Imported ${r.added} new readings${r.logs ? ` and ${r.logs} log entries` : ''}`);
      setNeedOrder(false);
      onDone();
    } catch (e) {
      const msg = errorText(e);
      if (/month-first or day-first/.test(msg)) setNeedOrder(true);
      toast.error(msg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="Import history from LibreView">
      <p className="text-[14px]" style={soft}>On libreview.com, open <i>Glucose history</i> and choose <i>Download glucose data</i>. Pick the CSV file here. It stays on this PC, encrypted.</p>
      {needOrder && (
        <div className="mt-3">
          <Segmented value={order} onChange={setOrder} options={[{ id: 'mdy', label: 'Month first (12-31)' }, { id: 'dmy', label: 'Day first (31-12)' }]} />
        </div>
      )}
      <label className="mt-3 jos-btn inline-flex items-center gap-2 cursor-pointer">
        <Upload size={15} /> {busy ? 'Importing…' : 'Choose CSV file'}
        <input type="file" accept=".csv,text/csv" className="sr-only" aria-label="LibreView CSV file" onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ''; }} disabled={busy} />
      </label>
    </Panel>
  );
}

// -- now ----------------------------------------------------------------------------

function NowCard({ now, range, onRefresh, busy }: { now: Now | null; range: [number, number]; onRefresh: () => void; busy: boolean }) {
  const has = now && now.value !== undefined;
  const color = has ? bandColor(now.value!, range) : 'var(--color-text-tertiary)';
  const stateColor = now?.state === 'live' ? 'var(--color-success)' : now?.state === 'stale' || now?.state === 'disconnected' ? 'var(--color-warning)' : 'var(--color-text-tertiary)';
  return (
    <section className="jos-panel p-5" aria-label="Current glucose">
      <div className="flex items-center justify-between">
        <div className="jos-label">Glucose now</div>
        <button type="button" className="jos-btn-ghost p-1.5 rounded-lg" onClick={onRefresh} aria-label="Check for a new reading" disabled={busy}>
          <RefreshCw size={15} className={busy ? 'animate-spin' : ''} />
        </button>
      </div>
      {has ? (
        <>
          <div className="mt-2 flex items-baseline gap-3">
            <span className="text-[44px] leading-none font-semibold tabular-nums" style={{ color }} data-testid="glucose-value">{now.value!.toFixed(1)}</span>
            <span className="text-[26px]" style={{ color }} aria-hidden>{now.arrow}</span>
            <span className="text-[14px]" style={muted}>mmol/L</span>
          </div>
          <div className="mt-2 text-[14px]" style={soft}>
            {now.trend_text ? `${now.trend_text.replace(/^./, (c) => c.toUpperCase())} · ` : ''}
            <span style={now.state === 'live' ? soft : { color: 'var(--color-warning)', fontWeight: 600 }} data-testid="glucose-age">{now.age_text}</span>
          </div>
        </>
      ) : (
        <div className="mt-3 text-[15px]" style={soft}>{now?.state === 'no_data' ? 'Connected. Waiting for the first reading.' : 'No readings yet.'}</div>
      )}
      <div className="mt-3 flex items-center gap-2 text-[13px]">
        <span className="inline-block w-2 h-2 rounded-full" style={{ background: stateColor }} />
        <span style={soft}>{now ? STATE_LABEL[now.state] : '—'}</span>
        {now?.source_name && <span style={muted}>· {now.source_name}</span>}
      </div>
      {now?.state === 'stale' && <p className="mt-2 text-[13px]" style={{ color: 'var(--color-warning)' }}>This reading isn't current. Check your Libre app or reader.</p>}
      {now?.state === 'disconnected' && <p className="mt-2 text-[13px]" style={{ color: 'var(--color-warning)' }}>{now.error}</p>}
    </section>
  );
}

function RangeBar({ s }: { s: Stats }) {
  const parts = [
    { k: 'very_high', label: 'Very high', v: s.very_high, c: '#C08BE0' },
    { k: 'high', label: 'High', v: s.high, c: 'var(--color-warning)' },
    { k: 'in_range', label: 'In range', v: s.in_range, c: 'var(--color-success)' },
    { k: 'low', label: 'Low', v: s.low, c: '#E0A458' },
    { k: 'very_low', label: 'Very low', v: s.very_low, c: 'var(--color-error)' },
  ];
  return (
    <div className="flex gap-4 items-stretch">
      <div className="w-6 rounded-md overflow-hidden flex flex-col" style={{ minHeight: 120 }} role="img" aria-label={`${s.in_range}% in range`}>
        {parts.map((p) => <div key={p.k} style={{ background: p.c, flexGrow: p.v, flexBasis: 0, minHeight: p.v > 0 ? 2 : 0 }} />)}
      </div>
      <table className="text-[14px] flex-1">
        <tbody>
          {parts.map((p) => (
            <tr key={p.k}>
              <td className="py-0.5 pr-3" style={soft}><span className="inline-block w-2 h-2 rounded-sm mr-2" style={{ background: p.c }} />{p.label}</td>
              <td className="text-right tabular-nums" style={p.k === 'in_range' ? { ...strong, fontWeight: 600 } : soft}>{Math.round(p.v)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SummaryCards({ period, setPeriod, summary }: { period: string; setPeriod: (p: string) => void; summary: Summary | null }) {
  const s = summary?.stats;
  const prev = summary?.previous;
  const diff = s && prev ? Math.round(s.in_range - prev.in_range) : null;
  return (
    <>
      <section className="jos-panel p-5" aria-label="Time in range">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="jos-label">Time in range · {summary?.label ?? ''}</div>
          <select className="jos-input py-1 text-[13px]" value={period} onChange={(e) => setPeriod(e.target.value)} aria-label="Period">
            {PERIODS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </div>
        {s ? (
          <div className="mt-3">
            <RangeBar s={s} />
            <p className="mt-3 text-[13px]" style={muted}>
              Range {s.range[0]}–{s.range[1]} mmol/L{summary?.goal ? ` · goal ${summary.goal}%` : ''}
              {diff !== null && diff !== 0 ? ` · ${diff > 0 ? 'up' : 'down'} ${Math.abs(diff)} on the period before` : ''}
            </p>
          </div>
        ) : <Empty>No readings in this period.</Empty>}
      </section>
      <section className="jos-panel p-5" aria-label="Averages">
        <div className="jos-label">Averages · {summary?.label ?? ''}</div>
        {s ? (
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-[14px]">
            <div><dt style={muted}>Average</dt><dd className="text-[22px] font-semibold tabular-nums" style={strong}>{s.mean.toFixed(1)}</dd></div>
            <div><dt style={muted}>GMI</dt><dd className="text-[22px] font-semibold tabular-nums" style={strong}>{s.gmi.toFixed(1)}%</dd></div>
            <div><dt style={muted}>Variability (CV)</dt><dd className="tabular-nums" style={{ color: s.cv > 36 ? 'var(--color-warning)' : 'var(--color-text)' }}>{s.cv.toFixed(0)}%</dd></div>
            <div><dt style={muted}>Lowest · highest</dt><dd className="tabular-nums" style={strong}>{s.min.toFixed(1)} · {s.max.toFixed(1)}</dd></div>
            <div className="col-span-2"><dt style={muted}>Data</dt><dd style={soft}>{s.readings.toLocaleString()} readings{s.coverage !== undefined ? `, ${Math.round(s.coverage)}% of the time covered` : ''}{s.coverage !== undefined && s.coverage < 70 ? ' (too little to rely on)' : ''}</dd></div>
          </dl>
        ) : <Empty>—</Empty>}
      </section>
    </>
  );
}

// -- graphs -------------------------------------------------------------------------

function GraphPanel({ refresh }: { refresh: number }) {
  const [view, setView] = useState<'day' | 'week' | 'overlay'>('day');
  const [day, setDay] = useState(isoDay(new Date()));
  const [g, setG] = useState<DayGraph | OverlayGraph | null>(null);

  useEffect(() => {
    healthApi.graph(view, day).then(setG).catch((e) => toast.error(errorText(e)));
  }, [view, day, refresh]);

  const today = isoDay(new Date());
  const top = useMemo(() => {
    if (!g) return 15;
    const vals = g.view === 'overlay' ? g.days.flatMap((d) => d.points.map((p) => p.v)) : g.points.map((p) => p.v);
    return Math.max(15, Math.ceil(Math.max(0, ...vals) + 1));
  }, [g]);

  return (
    <Panel
      title="Glucose"
      aside={
        <div className="flex items-center gap-2">
          <Segmented value={view} onChange={setView} options={[{ id: 'day', label: 'Day' }, { id: 'week', label: 'Week' }, { id: 'overlay', label: 'Days overlaid' }]} />
          <button type="button" className="jos-btn-ghost p-1.5 rounded-lg" onClick={() => setDay(shiftDay(day, view === 'day' ? -1 : -7))} aria-label="Earlier"><ChevronLeft size={16} /></button>
          <span className="text-[13px] tabular-nums min-w-[84px] text-center" style={soft}>{day === today ? 'Today' : day}</span>
          <button type="button" className="jos-btn-ghost p-1.5 rounded-lg" onClick={() => setDay(shiftDay(day, view === 'day' ? 1 : 7))} aria-label="Later" disabled={day >= today}><ChevronRight size={16} /></button>
        </div>
      }
    >
      {!g ? <Empty>Loading…</Empty> : g.view === 'overlay' ? (
        g.days.every((d) => d.points.length === 0) ? <Empty>No readings in these seven days.</Empty> : (
          <div style={{ height: 300 }} aria-label="Seven days overlaid">
            <ResponsiveContainer>
              <LineChart margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
                <CartesianGrid stroke="rgba(128,220,232,0.07)" vertical={false} />
                <ReferenceArea y1={g.range[0]} y2={g.range[1]} fill="rgba(118,188,164,0.12)" stroke="none" />
                <XAxis type="number" dataKey="m" domain={[0, 1440]} ticks={[0, 240, 480, 720, 960, 1200, 1440]} tickFormatter={(m: number) => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:00`} stroke="var(--color-text-tertiary)" fontSize={12} />
                <YAxis domain={[2, top]} stroke="var(--color-text-tertiary)" fontSize={12} />
                <Tooltip contentStyle={{ background: '#111920', border: '1px solid rgba(128,220,232,0.2)', borderRadius: 8 }} labelFormatter={(m) => `${String(Math.floor(Number(m) / 60)).padStart(2, '0')}:${String(Number(m) % 60).padStart(2, '0')}`} formatter={(v, name) => [`${Number(v).toFixed(1)} mmol/L`, String(name)]} />
                {g.days.map((d, i) => (
                  <Line key={d.day} data={d.points} dataKey="v" name={d.day} dot={false} isAnimationActive={false} strokeWidth={i === g.days.length - 1 ? 2.2 : 1.3} stroke={OVERLAY_COLORS[i % OVERLAY_COLORS.length]} />
                ))}
              </LineChart>
            </ResponsiveContainer>
            <p className="text-[12.5px] mt-1" style={muted}>Each line is one day, oldest darkest; the brightest is {g.day}.</p>
          </div>
        )
      ) : g.points.length === 0 ? <Empty>No readings for this {view}.</Empty> : (
        <div style={{ height: 300 }} aria-label={`Glucose graph, ${view}`}>
          <ResponsiveContainer>
            <LineChart data={g.points} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="rgba(128,220,232,0.07)" vertical={false} />
              <ReferenceArea y1={g.range[0]} y2={g.range[1]} fill="rgba(118,188,164,0.12)" stroke="none" />
              <XAxis type="number" dataKey="t" domain={[g.start, g.end]} tickFormatter={view === 'day' ? clock : shortDay} stroke="var(--color-text-tertiary)" fontSize={12} tickCount={view === 'day' ? 7 : 8} />
              <YAxis domain={[2, top]} stroke="var(--color-text-tertiary)" fontSize={12} />
              <Tooltip contentStyle={{ background: '#111920', border: '1px solid rgba(128,220,232,0.2)', borderRadius: 8 }} labelFormatter={(t) => new Date(Number(t) * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' })} formatter={(v) => [`${Number(v).toFixed(1)} mmol/L`, 'Glucose']} />
              {g.logs.filter((e) => e.kind === 'meal' || e.kind === 'exercise' || e.kind === 'insulin').map((e) => (
                <ReferenceLine key={e.id} x={e.ts} stroke={e.kind === 'exercise' ? 'rgba(128,220,232,0.55)' : e.kind === 'meal' ? 'rgba(224,164,88,0.55)' : 'rgba(192,139,224,0.45)'} strokeDasharray="3 3" label={{ value: e.kind === 'exercise' ? (e.activity ?? 'training') : e.kind === 'meal' ? 'meal' : 'insulin', position: 'insideTopLeft', fill: 'var(--color-text-tertiary)', fontSize: 11 }} />
              ))}
              <Line dataKey="v" dot={false} isAnimationActive={false} stroke="var(--color-accent)" strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
          {g.summary && (
            <p className="text-[13px] mt-1" style={muted}>
              {g.summary.in_range.toFixed(0)}% in range, average {g.summary.mean.toFixed(1)} mmol/L, {g.summary.below.toFixed(0)}% below, {g.summary.above.toFixed(0)}% above. Shaded: your range {g.range[0]}–{g.range[1]}. Dashed lines: meals, training and insulin you logged.
            </p>
          )}
        </div>
      )}
    </Panel>
  );
}

// -- patterns, training, reports --------------------------------------------------------

function PatternsPanel({ refresh }: { refresh: number }) {
  const [days, setDays] = useState('14');
  const [p, setP] = useState<Patterns | null>(null);
  const [t, setT] = useState<Training | null>(null);
  useEffect(() => {
    healthApi.patterns(Number(days)).then(setP).catch((e) => toast.error(errorText(e)));
    healthApi.training(7).then(setT).catch(() => setT(null));
  }, [days, refresh]);
  return (
    <Panel title="Patterns" aside={<Segmented value={days} onChange={setDays} options={[{ id: '7', label: '7 days' }, { id: '14', label: '14' }, { id: '30', label: '30' }]} />}>
      {!p ? <Empty>Loading…</Empty> : (
        <>
          {p.findings.length ? (
            <ul className="space-y-1.5 text-[14px]" style={strong}>
              {p.findings.map((f) => <li key={f} className="flex gap-2"><span style={{ color: 'var(--color-accent)' }}>•</span>{f}</li>)}
            </ul>
          ) : <Empty>Nothing stands out yet. Patterns need a few days of readings, and your meals and training logged.</Empty>}
          <table className="mt-4 w-full text-[13.5px]">
            <thead><tr className="jos-label text-left"><th className="py-1 font-normal">Time of day</th><th className="font-normal text-right">In range</th><th className="font-normal text-right">Below</th><th className="font-normal text-right">Above</th><th className="font-normal text-right">Average</th></tr></thead>
            <tbody>
              {p.by_time.map((b) => (
                <tr key={b.part} style={line}>
                  <td className="py-1.5" style={soft}>{b.part} <span style={muted}>{b.hours}</span></td>
                  <td className="text-right tabular-nums" style={strong}>{b.in_range === null ? '—' : `${Math.round(b.in_range)}%`}</td>
                  <td className="text-right tabular-nums" style={{ color: (b.below ?? 0) >= 4 ? '#E0A458' : 'var(--color-text-secondary)' }}>{b.below === null ? '—' : `${Math.round(b.below)}%`}</td>
                  <td className="text-right tabular-nums" style={soft}>{b.above === null ? '—' : `${Math.round(b.above)}%`}</td>
                  <td className="text-right tabular-nums" style={soft}>{b.mean === null ? '—' : b.mean.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-5 jos-label">Training this week</div>
          <p className="mt-1.5 text-[14px]" style={strong} data-testid="training-text">{t?.text ?? '—'}</p>
          {t && t.sessions.length > 0 && (
            <table className="mt-2 w-full text-[13.5px]">
              <thead><tr className="jos-label text-left"><th className="py-1 font-normal">Session</th><th className="font-normal text-right">Start → end</th><th className="font-normal text-right">Lowest after</th></tr></thead>
              <tbody>
                {t.sessions.map((s) => (
                  <tr key={`${s.day}${s.time}`} style={line}>
                    <td className="py-1.5" style={soft}>{s.day.slice(5)} {s.time} · {s.activity}, {s.minutes} min</td>
                    <td className="text-right tabular-nums" style={strong}>{s.start ?? '—'} → {s.end ?? '—'}</td>
                    <td className="text-right tabular-nums" style={soft}>{s.lowest_after ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </Panel>
  );
}

function ReportPanel({ refresh }: { refresh: number }) {
  const [kind, setKind] = useState('weekly');
  const [r, setR] = useState<Report | null>(null);
  useEffect(() => { healthApi.report(kind).then(setR).catch((e) => toast.error(errorText(e))); }, [kind, refresh]);
  return (
    <Panel title="Report" aside={<Segmented value={kind} onChange={setKind} options={[{ id: 'daily', label: 'Yesterday' }, { id: 'weekly', label: 'Week' }, { id: 'monthly', label: 'Month' }]} />}>
      {r ? <p className="text-[14.5px] leading-relaxed" style={strong}>{r.text}</p> : <Empty>Loading…</Empty>}
      <p className="mt-2 text-[12.5px]" style={muted}>Ask Alfred “how was my week?” to hear it.</p>
    </Panel>
  );
}

// -- the log --------------------------------------------------------------------------------

const KINDS: { id: LogEntry['kind']; label: string }[] = [
  { id: 'meal', label: 'Meal' },
  { id: 'exercise', label: 'Training' },
  { id: 'insulin', label: 'Insulin' },
  { id: 'sleep', label: 'Sleep' },
  { id: 'weight', label: 'Weight' },
  { id: 'note', label: 'Note' },
];

function LogPanel({ refresh, onChange }: { refresh: number; onChange: () => void }) {
  const [items, setItems] = useState<LogEntry[]>([]);
  const [kind, setKind] = useState<LogEntry['kind']>('meal');
  const [f, setF] = useState<Record<string, string>>({});
  const load = useCallback(() => { healthApi.logs(14).then((r) => setItems(r.logs)).catch((e) => toast.error(errorText(e))); }, []);
  useEffect(load, [load, refresh]);

  const set = (k: string) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const num = (k: string) => (f[k] ? Number(f[k]) : undefined);

  const save = async () => {
    const entry: NewLog = { kind, when: f.when || undefined, text: f.text || undefined };
    if (kind === 'meal') entry.carbs = num('carbs');
    if (kind === 'insulin') { entry.units = num('units'); entry.insulin = f.insulin || 'rapid'; }
    if (kind === 'exercise') { entry.activity = f.activity || 'boxing'; entry.minutes = num('minutes'); entry.intensity = f.intensity || undefined; }
    if (kind === 'sleep') entry.hours = num('hours');
    if (kind === 'weight') entry.kg = num('kg');
    try {
      await healthApi.addLog(entry);
      setF({});
      toast.success('Logged');
      load();
      onChange();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const remove = async (id: string) => {
    try {
      await healthApi.deleteLog(id);
      load();
      onChange();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  return (
    <Panel title="Log">
      <p className="text-[13.5px]" style={muted}>Or just tell Alfred: “log boxing, an hour” or “I had a chicken wrap, about 45 carbs”.</p>
      <div className="mt-3">
        <Segmented value={kind} onChange={(k) => { setKind(k); setF({}); }} options={KINDS} />
      </div>
      <div className="mt-3 flex flex-wrap gap-2.5 items-center">
        {kind === 'meal' && <>
          <input className="jos-input flex-1 min-w-[180px]" placeholder="What you ate" value={f.text ?? ''} onChange={set('text')} aria-label="What you ate" />
          <input className="jos-input w-[110px]" type="number" placeholder="Carbs g" value={f.carbs ?? ''} onChange={set('carbs')} aria-label="Carbs in grams" />
        </>}
        {kind === 'exercise' && <>
          <select className="jos-input" value={f.activity ?? 'boxing'} onChange={set('activity')} aria-label="Activity">
            {['boxing', 'weightlifting', 'running', 'walking', 'cycling', 'football', 'swimming', 'other'].map((a) => <option key={a} value={a}>{a.replace(/^./, (c) => c.toUpperCase())}</option>)}
          </select>
          <input className="jos-input w-[110px]" type="number" placeholder="Minutes" value={f.minutes ?? ''} onChange={set('minutes')} aria-label="Minutes" />
          <select className="jos-input" value={f.intensity ?? ''} onChange={set('intensity')} aria-label="Intensity">
            <option value="">Intensity</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
          </select>
        </>}
        {kind === 'insulin' && <>
          <input className="jos-input w-[110px]" type="number" placeholder="Units" value={f.units ?? ''} onChange={set('units')} aria-label="Units taken" />
          <select className="jos-input" value={f.insulin ?? 'rapid'} onChange={set('insulin')} aria-label="Insulin type">
            <option value="rapid">Rapid-acting</option><option value="long">Long-acting</option><option value="other">Other</option>
          </select>
          <span className="text-[12.5px]" style={muted}>A record of what you took. ALFRED never suggests amounts.</span>
        </>}
        {kind === 'sleep' && <input className="jos-input w-[130px]" type="number" step="0.5" placeholder="Hours" value={f.hours ?? ''} onChange={set('hours')} aria-label="Hours of sleep" />}
        {kind === 'weight' && <input className="jos-input w-[130px]" type="number" step="0.1" placeholder="kg" value={f.kg ?? ''} onChange={set('kg')} aria-label="Weight in kg" />}
        {kind !== 'meal' && <input className="jos-input flex-1 min-w-[160px]" placeholder={kind === 'note' ? 'Note' : 'Note (optional)'} value={f.text ?? ''} onChange={set('text')} aria-label="Note" />}
        <input className="jos-input w-[110px]" type="time" value={f.when ?? ''} onChange={set('when')} aria-label="Time (empty for now)" />
        <button type="button" className="jos-btn jos-btn-primary" onClick={() => void save()}>Log it</button>
      </div>
      <ul className="mt-4" aria-label="Recent log">
        {items.length === 0 && <Empty>Nothing logged in the last 14 days.</Empty>}
        {items.slice(0, 25).map((e) => (
          <li key={e.id} className="flex items-center gap-3 py-2 text-[14px]" style={line}>
            <span className="tabular-nums w-[92px] shrink-0" style={muted}>{e.day.slice(5)} {e.time}</span>
            <span className="w-[72px] shrink-0 jos-label">{KINDS.find((k) => k.id === e.kind)?.label}</span>
            <span className="flex-1 min-w-0 truncate" style={strong}>{describeLog(e)}{e.kind !== 'note' && e.text && e.kind !== 'meal' ? ` · ${e.text}` : ''}</span>
            {e.source === 'libreview' && <span className="text-[12px]" style={muted}>LibreView</span>}
            <button type="button" className="jos-btn-ghost p-1 rounded" onClick={() => void remove(e.id)} aria-label={`Delete ${KINDS.find((k) => k.id === e.kind)?.label} at ${e.time}`}><Trash2 size={14} /></button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

// -- settings -------------------------------------------------------------------------------

function NumberField({ label, value, step = 0.1, onSave, hint }: { label: string; value: number; step?: number; onSave: (v: number) => void; hint?: string }) {
  return (
    <Row label={label} hint={hint}>
      <input key={value} className="jos-input w-[120px]" type="number" step={step} defaultValue={value} aria-label={label} onBlur={(e) => { const v = Number(e.target.value); if (e.target.value !== '' && v !== value) onSave(v); }} />
    </Row>
  );
}

function SettingsPanel({ st, onChange }: { st: HealthStatus; onChange: (s: HealthStatus) => void }) {
  const s = st.settings;
  const [erase, setErase] = useState('');
  const save = async (c: Partial<HealthSettings>) => {
    try {
      onChange(await healthApi.saveSettings(c));
      toast.success('Saved');
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  const disconnect = async () => {
    try { onChange(await healthApi.disconnect()); toast.success('Disconnected. Your login was removed from this PC.'); } catch (e) { toast.error(errorText(e)); }
  };
  const wipe = async () => {
    try { onChange(await healthApi.erase()); setErase(''); toast.success('All health data erased'); } catch (e) { toast.error(errorText(e)); }
  };
  return (
    <div className="mt-5 grid gap-5 xl:grid-cols-2">
      <Panel title="Range and alerts">
        <NumberField label="Range low (mmol/L)" value={s.range_low} onSave={(v) => void save({ range_low: v })} hint="Confirm your range with your diabetes team." />
        <NumberField label="Range high (mmol/L)" value={s.range_high} onSave={(v) => void save({ range_high: v })} />
        <NumberField label="Alert below (mmol/L)" value={s.alert_low} onSave={(v) => void save({ alert_low: v })} />
        <NumberField label="Alert above (mmol/L)" value={s.alert_high} onSave={(v) => void save({ alert_high: v })} />
        <Row label="Alert when falling fast">
          <Toggle checked={s.alert_fall} onChange={(v) => void save({ alert_fall: v })} label="Alert when falling fast" />
        </Row>
        <NumberField label="Warn after minutes without a reading" step={5} value={s.alert_stale} onSave={(v) => void save({ alert_stale: v })} hint="0 turns it off." />
        <p className="mt-2 text-[13px] flex gap-2" style={{ color: 'var(--color-warning)' }}><Info size={15} className="shrink-0 mt-0.5" /> {st.alert_note} They only work while ALFRED is open on this PC.</p>
      </Panel>
      <div className="grid gap-5">
        <Panel title={<span className="flex items-center gap-2"><ShieldCheck size={16} style={{ color: 'var(--color-accent)' }} /> Who may read your health data</span>}>
          <Segmented value={s.ai} onChange={(v) => void save({ ai: v })} options={[{ id: 'local', label: 'Local model only (private)' }, { id: 'cloud', label: 'Claude may read it' }]} />
          {s.ai === 'local' ? (
            <div className="mt-3">
              <Row label="Local model for health questions" hint="Questions about glucose, meals and training go to this model. Nothing leaves the PC.">
                <select className="jos-input w-full" value={s.local_model} onChange={(e) => void save({ local_model: e.target.value })} aria-label="Local model for health">
                  <option value="">{st.health_model && !s.local_model ? `The budget fallback (${st.health_model})` : 'The budget fallback model'}</option>
                  {st.local_models.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </Row>
              {!st.health_model && <p className="mt-1 text-[13px]" style={{ color: 'var(--color-warning)' }}>No local model is set up, so Alfred can't answer health questions by voice or chat yet. This page works without one. Install Ollama and a model (see the setup guide), or allow Claude.</p>}
            </div>
          ) : <p className="mt-3 text-[13px]" style={soft}>Claude (Anthropic) receives the figures Alfred looks up when you ask about your health. Anthropic's API terms say API data isn't used to train their models by default.</p>}
        </Panel>
        <Panel title="Goals">
          <NumberField label="Time in range goal (%)" step={5} value={s.tir_goal} onSave={(v) => void save({ tir_goal: v })} />
          <NumberField label="Training sessions a week" step={1} value={s.sessions_goal} onSave={(v) => void save({ sessions_goal: v })} hint="0: no goal." />
          <NumberField label="Weight goal (kg)" step={0.5} value={s.weight_goal ?? 0} onSave={(v) => void save({ weight_goal: v || null })} />
        </Panel>
        <Panel title="Connection and data">
          <p className="text-[14px]" style={soft}>{st.connected ? <>Reading from <b style={strong}>{st.source_name}</b>{st.account ? ` (${st.account})` : ''}.</> : 'No live connection.'} {st.readings.toLocaleString()} readings stored, encrypted, on this PC.</p>
          <div className="mt-3 flex flex-wrap gap-2 items-center">
            {st.connected && <button type="button" className="jos-btn" onClick={() => void disconnect()}>Disconnect</button>}
            <input className="jos-input w-[150px]" placeholder="Type ERASE" value={erase} onChange={(e) => setErase(e.target.value)} aria-label="Type ERASE to confirm" />
            <button type="button" className="jos-btn" disabled={erase !== 'ERASE'} onClick={() => void wipe()} style={{ color: 'var(--color-error)' }}>Erase all health data</button>
          </div>
        </Panel>
      </div>
    </div>
  );
}

// -- the page --------------------------------------------------------------------------------

export function HealthPage() {
  const [st, setSt] = useState<HealthStatus | null>(null);
  const [problem, setProblem] = useState('');
  const [now, setNow] = useState<Now | null>(null);
  const [period, setPeriod] = useState('14d');
  const [summary, setSummary] = useState<Summary | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);

  const loadStatus = useCallback(() => {
    healthApi.status().then((s) => { setSt(s); setProblem(''); }).catch((e) => setProblem(errorText(e)));
  }, []);
  useEffect(loadStatus, [loadStatus]);

  const ready = Boolean(st?.enabled);
  useEffect(() => {
    if (!ready) return;
    const tick = () => healthApi.now().then(setNow).catch(() => undefined);
    tick();
    const t = setInterval(tick, 60_000);
    return () => clearInterval(t);
  }, [ready, refresh]);
  useEffect(() => {
    if (!ready) return;
    healthApi.summary(period).then(setSummary).catch((e) => toast.error(errorText(e)));
  }, [ready, period, refresh]);

  const bump = () => { setRefresh((x) => x + 1); loadStatus(); };
  const check = async () => {
    setBusy(true);
    try {
      const r = await healthApi.sync();
      setNow(r.now);
      if (r.error) toast.error(r.error);
      bump();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const title = <span className="flex items-center gap-2.5"><Droplet size={24} style={{ color: 'var(--color-accent)' }} /> Health</span>;
  const intro = 'Your glucose with its age and trend, time in range, patterns, and a log of meals, training, sleep and weight. Private to your Personal workspace and encrypted on this PC.';

  if (problem) return <Page label="Personal" title={title}><Panel className="mt-6"><Empty>{problem}</Empty></Panel></Page>;
  if (!st) return <Page label="Personal" title={title}><Empty>Loading…</Empty></Page>;
  if (!st.enabled) {
    return (
      <Page label="Personal" title={title} intro={intro}>
        <Disclaimer text={st.disclaimer} />
        <Panel className="mt-5" title="Switch Health on">
          <p className="text-[14px]" style={soft}>Health is off. Switch it on to connect your FreeStyle Libre, import history from LibreView, and keep a log. Readings and logs stay on this PC, encrypted.</p>
          <button type="button" className="mt-3 jos-btn jos-btn-primary" onClick={() => { void healthApi.enable(true).then(bump).catch((e) => toast.error(errorText(e))); }}>Switch Health on</button>
        </Panel>
      </Page>
    );
  }

  const range: [number, number] = [st.settings.range_low, st.settings.range_high];
  return (
    <Page wide label="Personal" title={title} intro={intro}>
      <Disclaimer text={st.disclaimer} />
      {!st.connected && (
        <div className="mt-5 grid gap-5 xl:grid-cols-2">
          <Setup onDone={(s) => { setSt(s); bump(); }} />
          <ImportCsv onDone={bump} />
        </div>
      )}
      {(st.connected || st.readings > 0) && (
        <>
          <div className="mt-5 grid gap-4 md:grid-cols-3">
            <NowCard now={now} range={range} onRefresh={() => void check()} busy={busy} />
            <SummaryCards period={period} setPeriod={setPeriod} summary={summary} />
          </div>
          <div className="mt-5"><GraphPanel refresh={refresh} /></div>
          <div className="mt-5 grid gap-5 2xl:grid-cols-2">
            <PatternsPanel refresh={refresh} />
            <div className="grid gap-5 content-start">
              <ReportPanel refresh={refresh} />
              {st.connected && <ImportCsv onDone={bump} />}
            </div>
          </div>
        </>
      )}
      <div className="mt-5"><LogPanel refresh={refresh} onChange={bump} /></div>
      <SettingsPanel st={st} onChange={(s) => { setSt(s); bump(); }} />
    </Page>
  );
}
