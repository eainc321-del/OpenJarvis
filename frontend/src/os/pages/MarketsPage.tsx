// jarvis-os: the Markets page. A stock and crypto watchlist, research on one
// symbol, price alerts and the daily move worth a pop-up. Research only.
import { useCallback, useEffect, useState } from 'react';
import { BellRing, ExternalLink, Info, KeyRound, Mic, RefreshCw, Search, Trash2, X } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type AddKind, type MarketsStatus, type NewsItem, type Quote, type Research, type Watchlist } from '../modules/api';
import { PortfolioPanel } from '../markets/PortfolioPanel';
import { ResearchSettingsPanel } from '../markets/ResearchSettingsPanel';
import { ChartView, CompanyView, ReportView, ScreenView } from '../markets/ResearchViews';
import { big, priceText, usd } from '../markets/format';
import { Segmented } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

type KindChoice = 'auto' | AddKind;

const KINDS: { id: KindChoice; label: string }[] = [
  { id: 'auto', label: 'Any' },
  { id: 'stock', label: 'Stock or fund' },
  { id: 'crypto', label: 'Crypto' },
  { id: 'fx', label: 'Currency' },
  { id: 'index', label: 'Index' },
  { id: 'commodity', label: 'Commodity' },
];

type Tab = 'chart' | 'overview' | 'company' | 'sharia' | 'report';

const NEWS_COLOR: Record<string, string> = {
  confirmed: 'var(--color-success)',
  reported: 'var(--color-accent)',
  unconfirmed: 'var(--color-warning)',
  opinion: 'var(--color-text-tertiary)',
};

function NewsTag({ n }: { n: NewsItem }) {
  if (!n.label) return null;
  const c = NEWS_COLOR[n.label] ?? 'var(--color-text-tertiary)';
  return (
    <span className="ml-2 px-1.5 py-px rounded text-[11px] whitespace-nowrap" title={n.why} style={{ border: `1px solid ${c}`, color: c }}>
      {n.label_text ?? n.label}
    </span>
  );
}

const muted = { color: 'var(--color-text-tertiary)' };
const soft = { color: 'var(--color-text-secondary)' };
const line = { borderTop: '1px solid var(--color-border-subtle)' };

function Change({ v }: { v: number | null }) {
  if (v === null || v === undefined) return <span style={muted}>—</span>;
  const color = v > 0 ? 'var(--color-success)' : v < 0 ? 'var(--color-error)' : 'var(--color-text-tertiary)';
  return <span style={{ color }}>{v > 0 ? '+' : ''}{v.toFixed(2)}%</span>;
}

/** About a week of prices as a small line; green when it ended higher. */
function Spark({ points }: { points: number[] }) {
  if (points.length < 2) return <span style={muted}>—</span>;
  const w = 96;
  const h = 26;
  const lo = Math.min(...points);
  const hi = Math.max(...points);
  const span = hi - lo || 1;
  const d = points
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${((i / (points.length - 1)) * w).toFixed(1)},${(h - 2 - ((p - lo) / span) * (h - 4)).toFixed(1)}`)
    .join(' ');
  const up = points[points.length - 1] >= points[0];
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`7 days, ${up ? 'up' : 'down'}`}>
      <path d={d} fill="none" stroke={up ? 'var(--color-success)' : 'var(--color-error)'} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

function fact(label: string, v: number | null): string {
  if (v === null || v === undefined) return '—';
  if (label.endsWith('%')) return `${v > 0 ? '+' : ''}${v.toFixed(2)}%`;
  if (/cap|volume/i.test(label)) return big(v);
  if (/price|high|low/i.test(label)) return usd(v);
  if (/supply/i.test(label)) return v.toLocaleString(undefined, { maximumFractionDigits: 0 });
  return v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function KeySetup({ onSaved }: { onSaved: (s: MarketsStatus) => void }) {
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      onSaved(await modulesApi.setStockKey(key.trim()));
      setKey('');
      toast.success('Stocks are on');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel className="mt-5" title={<span className="inline-flex items-center gap-2"><KeyRound size={16} style={{ color: 'var(--color-accent)' }} /> Turn on stocks (free, 2 minutes)</span>}>
      <p className="text-[14px]" style={soft}>Crypto works already. For stocks Alfred uses Finnhub, which is free:</p>
      <ol className="mt-2 grid gap-1 text-[14px] list-decimal pl-5" style={soft}>
        <li>
          Go to{' '}
          <a href="https://finnhub.io/register" target="_blank" rel="noreferrer" style={{ color: 'var(--color-accent)' }}>
            finnhub.io/register <ExternalLink size={12} className="inline" />
          </a>{' '}
          and sign up (free plan).
        </li>
        <li>Copy the API key on your dashboard.</li>
        <li>Paste it here. It's kept only on this computer.</li>
      </ol>
      <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (key.trim()) void save(); }}>
        <input className="jos-input h-10 flex-1 jos-mono" type="password" placeholder="Finnhub API key" value={key} onChange={(e) => setKey(e.target.value)} aria-label="Finnhub API key" autoComplete="off" />
        <button type="submit" className="jos-btn jos-btn-primary" disabled={busy || !key.trim()}>{busy ? 'Checking…' : 'Save'}</button>
      </form>
    </Panel>
  );
}

function ResearchPanel({ symbol, kind, onClose, onSettings }: { symbol: string; kind: string; onClose: () => void; onSettings: () => void }) {
  const [r, setR] = useState<Research | null>(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState<Tab>('chart');
  useEffect(() => {
    setR(null);
    setError('');
    modulesApi.research(symbol).then(setR).catch((e) => setError(errorText(e)));
  }, [symbol]);
  const tabs: { id: Tab; label: string }[] = [
    { id: 'chart', label: 'Chart' },
    { id: 'overview', label: 'Overview & news' },
    ...(kind === 'stock' ? [{ id: 'company' as Tab, label: 'Company accounts' }] : []),
    ...(kind !== 'fx' ? [{ id: 'sharia' as Tab, label: 'Sharia screen' }] : []),
    { id: 'report', label: 'Report' },
  ];
  const a = r?.analysts;
  const total = a ? a.strong_buy + a.buy + a.hold + a.sell + a.strong_sell : 0;
  return (
    <Panel
      className="mt-5"
      title={<span className="inline-flex items-center gap-2"><Search size={16} style={{ color: 'var(--color-accent)' }} /> {r ? `${r.name} (${r.symbol})` : `Researching ${symbol}…`}</span>}
      aside={<button type="button" className="jos-btn" aria-label="Close research" onClick={onClose}><X size={16} /></button>}
    >
      <div className="mb-4 overflow-x-auto"><Segmented<Tab> value={tab} options={tabs} onChange={setTab} /></div>
      {tab === 'chart' && <ChartView symbol={symbol} kind={kind} />}
      {tab === 'company' && <CompanyView symbol={symbol} />}
      {tab === 'sharia' && <ScreenView symbol={symbol} onSettings={onSettings} />}
      {tab === 'report' && <ReportView symbol={symbol} />}
      {tab === 'overview' && error && <p className="text-[14px]" style={{ color: 'var(--color-error)' }}>{error}</p>}
      {tab === 'overview' && !r && !error && <Empty>Loading…</Empty>}
      {tab === 'overview' && r && (
        <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
          <div className="min-w-0">
            {r.about && <p className="text-[14px]" style={soft}>{r.about}</p>}
            <div className="mt-2 flex flex-wrap gap-2 text-[12px]">
              {r.categories.map((c) => (
                <span key={c} className="px-2 py-0.5 rounded-full" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-tertiary)' }}>{c}</span>
              ))}
              {r.started && <span style={muted}>Since {r.started}</span>}
              {r.homepage && (
                <a href={r.homepage} target="_blank" rel="noreferrer" style={{ color: 'var(--color-accent)' }}>
                  Website <ExternalLink size={11} className="inline" />
                </a>
              )}
            </div>
            <dl className="mt-4 grid grid-cols-2 gap-x-6">
              {Object.entries(r.facts).map(([k, v]) => (
                <div key={k} className="flex items-baseline justify-between gap-3 py-1.5" style={line}>
                  <dt className="text-[13px]" style={muted}>{k.replace(/ %$/, '')}</dt>
                  <dd className="jos-mono text-[14px]" style={{ color: 'var(--color-text)' }}>{fact(k, v)}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="min-w-0 grid gap-4 content-start">
            {a && total > 0 && (
              <div>
                <div className="jos-label">Analyst ratings · {a.period}</div>
                <div className="mt-2 flex h-2.5 rounded-full overflow-hidden" role="img" aria-label={`${a.strong_buy + a.buy} buy, ${a.hold} hold, ${a.sell + a.strong_sell} sell`}>
                  <span style={{ width: `${((a.strong_buy + a.buy) / total) * 100}%`, background: 'var(--color-success)' }} />
                  <span style={{ width: `${(a.hold / total) * 100}%`, background: 'var(--color-text-tertiary)' }} />
                  <span style={{ width: `${((a.sell + a.strong_sell) / total) * 100}%`, background: 'var(--color-error)' }} />
                </div>
                <div className="mt-1.5 flex justify-between text-[12px] jos-mono" style={muted}>
                  <span>{a.strong_buy + a.buy} buy</span><span>{a.hold} hold</span><span>{a.sell + a.strong_sell} sell</span>
                </div>
                <p className="mt-1 text-[12px]" style={muted}>What Wall Street analysts say, not Alfred.</p>
              </div>
            )}
            {r.next_earnings && (
              <div className="text-[14px]" style={soft}>Next earnings report: <span className="jos-mono" style={{ color: 'var(--color-text)' }}>{r.next_earnings}</span></div>
            )}
            {r.news.length > 0 && (
              <div>
                <div className="jos-label">News this week</div>
                <p className="text-[12px]" style={muted}>Confirmed: the company or the SEC said it. Reported: a major outlet. Unconfirmed: hedged or one source.</p>
                <ul className="mt-1">
                  {r.news.map((n) => (
                    <li key={n.url} className="py-2" style={line}>
                      <a href={n.url} target="_blank" rel="noreferrer" className="text-[14px] hover:underline" style={{ color: 'var(--color-text)' }}>{n.headline}</a>
                      <div className="text-[12px]" style={muted}>{n.source} · {n.date}<NewsTag n={n} /></div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p className="text-[12px] inline-flex items-center gap-1.5" style={muted}><Info size={12} /> {r.note}</p>
          </div>
        </div>
      )}
    </Panel>
  );
}

export function MarketsPage() {
  const [status, setStatus] = useState<MarketsStatus | null>(null);
  const [data, setData] = useState<Watchlist | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [adding, setAdding] = useState('');
  const [kind, setKind] = useState<KindChoice>('auto');
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<{ symbol: string; kind: string } | null>(null);
  const [rule, setRule] = useState({ symbol: '', direction: 'above' as 'above' | 'below', price: '' });
  const [briefAt, setBriefAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setData(await modulesApi.watchlist());
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    modulesApi.marketsStatus().then(setStatus).catch((e) => setError(errorText(e)));
    modulesApi.briefingTime().then((r) => setBriefAt(r.time)).catch(() => setBriefAt(null));
    void load();
    const t = window.setInterval(() => void load(), 60_000);
    return () => window.clearInterval(t);
  }, [load]);

  const add = async () => {
    const text = adding.trim();
    if (!text) return;
    setBusy(true);
    try {
      const r = await modulesApi.watch(text, kind === 'auto' ? '' : kind);
      setData({ items: r.items, rules: r.rules });
      setAdding('');
      toast.success(`Added ${r.added.name || r.added.symbol}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (q: Quote) => {
    try {
      setData(await modulesApi.unwatch(q.symbol));
      if (open?.symbol === q.symbol) setOpen(null);
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const addRule = async () => {
    const price = Number(rule.price);
    if (!rule.symbol || !(price > 0)) return;
    try {
      const r = await modulesApi.addRule(rule.symbol, rule.direction, price);
      setData((d) => (d ? { ...d, rules: r.rules } : d));
      setRule({ ...rule, price: '' });
      toast.success('Alert set');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const removeRule = async (id: string) => {
    try {
      const r = await modulesApi.removeRule(id);
      setData((d) => (d ? { ...d, rules: r.rules } : d));
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const saveMove = async (n: number) => {
    try {
      setStatus(await modulesApi.marketsSettings({ move_alert: n }));
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const saveNews = async (news_alert: 'confirmed' | 'reported' | 'off') => {
    try {
      setStatus(await modulesApi.marketsSettings({ news_alert }));
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const saveBriefAt = async (time: string) => {
    try {
      setBriefAt((await modulesApi.setBriefingTime(time)).time);
      toast.success(time ? `Daily briefing at ${time}` : 'Daily briefing pop-up off');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const forgetKey = async () => {
    if (!window.confirm('Forget the Finnhub key? Stock prices stop until you add one again.')) return;
    try {
      setStatus(await modulesApi.setStockKey(''));
      void load();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const items = data?.items ?? [];

  return (
    <Page
      wide
      label="Personal"
      title="Markets"
      intro="Your stocks, funds, crypto and currencies at a glance, with charts, company accounts, research and alerts. Alfred can look things up and explain them; he doesn't trade or tell you what to buy."
      actions={
        <button type="button" className="jos-btn" aria-label="Refresh" title="Refresh" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
        </button>
      }
    >
      <div className="mt-5 flex items-start gap-3 p-3.5 rounded-xl text-[13px]" style={{ border: '1px solid var(--color-border)', background: 'rgba(128,220,232,0.04)', color: 'var(--color-text-secondary)' }}>
        <Info size={16} className="shrink-0 mt-0.5" style={{ color: 'var(--color-accent)' }} />
        <span>Research only, not financial advice. Prices can be delayed. Decisions about your money are yours.</span>
      </div>

      {error && <p className="mt-4 text-[14px]" role="alert" style={{ color: 'var(--color-error)' }}>{error}</p>}

      {status && !status.has_stock_key && <KeySetup onSaved={(s) => { setStatus(s); void load(); }} />}

      <Panel
        className="mt-5"
        title={<span>Watchlist {data && <span className="jos-mono" style={muted}>{items.length}</span>}</span>}
        aside={
          <form className="flex items-center gap-2 flex-wrap justify-end" onSubmit={(e) => { e.preventDefault(); void add(); }}>
            <Segmented<KindChoice> value={kind} options={KINDS} onChange={setKind} />
            <input className="jos-input h-9 w-48" placeholder="AAPL, Bitcoin, EUR/USD, gold…" value={adding} onChange={(e) => setAdding(e.target.value)} aria-label="Add to watchlist" />
            <button type="submit" className="jos-btn jos-btn-primary h-9" disabled={busy || !adding.trim()}>{busy ? 'Adding…' : 'Add'}</button>
          </form>
        }
      >
        {!data ? <Empty>Loading…</Empty> : items.length === 0 ? (
          <Empty>Nothing on your watchlist yet. Add a stock or coin above, or tell Alfred “add Bitcoin to my watchlist”.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[14px]">
              <thead>
                <tr className="text-left" style={muted}>
                  <th className="font-normal py-2 pr-3">Name</th>
                  <th className="font-normal py-2 px-3 text-right">Price</th>
                  <th className="font-normal py-2 px-3 text-right">Today</th>
                  <th className="font-normal py-2 px-3 text-right">7 days</th>
                  <th className="font-normal py-2 px-3 text-right">30 days</th>
                  <th className="font-normal py-2 px-3">Week</th>
                  <th className="py-2 pl-3" />
                </tr>
              </thead>
              <tbody>
                {items.map((q) => (
                  <tr key={`${q.kind}:${q.symbol}`} style={{ ...line, background: open?.symbol === q.symbol ? 'rgba(128,220,232,0.05)' : undefined }}>
                    <td className="py-2.5 pr-3">
                      <button type="button" className="text-left cursor-pointer" onClick={() => setOpen(open?.symbol === q.symbol ? null : { symbol: q.symbol, kind: q.kind })} title="Research">
                        <span className="jos-mono" style={{ color: 'var(--color-text)' }}>{q.symbol}</span>
                        <span className="ml-2" style={soft}>{q.name !== q.symbol ? q.name : ''}</span>
                        <span className="ml-2 text-[11px] uppercase tracking-wider" style={muted}>{q.kind === 'fx' ? 'currency' : q.kind}</span>
                        {q.tracks && <span className="block text-[12px]" style={muted}>Fund that tracks {q.tracks}</span>}
                      </button>
                      {q.error && <div className="text-[12px]" style={{ color: 'var(--color-warning)' }}>{q.error}</div>}
                    </td>
                    <td className="py-2.5 px-3 text-right jos-mono" style={{ color: 'var(--color-text)' }}>{q.kind === 'fx' ? (q.price === null ? '—' : priceText(q.price)) : usd(q.price)}</td>
                    <td className="py-2.5 px-3 text-right jos-mono"><Change v={q.change_day} /></td>
                    <td className="py-2.5 px-3 text-right jos-mono"><Change v={q.change_7d} /></td>
                    <td className="py-2.5 px-3 text-right jos-mono"><Change v={q.change_30d} /></td>
                    <td className="py-2.5 px-3"><Spark points={q.spark} /></td>
                    <td className="py-2.5 pl-3 text-right whitespace-nowrap">
                      <button type="button" className="jos-btn h-8 px-2.5" onClick={() => setOpen({ symbol: q.symbol, kind: q.kind })} aria-label={`Research ${q.symbol}`}><Search size={14} /></button>
                      <button type="button" className="jos-btn h-8 px-2.5 ml-1" onClick={() => void remove(q)} aria-label={`Remove ${q.symbol}`}><Trash2 size={14} /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-[12px]" style={muted}>Crypto from CoinGecko, stocks from Finnhub, currencies from Twelve Data. Indices and commodities are followed through a fund that tracks them. Updates every minute while this page is open. Click a name for its chart and research.</p>
          </div>
        )}
      </Panel>

      {open && (
        <ResearchPanel
          key={open.symbol}
          symbol={open.symbol}
          kind={open.kind}
          onClose={() => setOpen(null)}
          onSettings={() => document.getElementById('research-settings')?.scrollIntoView({ behavior: 'smooth' })}
        />
      )}

      <PortfolioPanel />

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Panel title={<span className="inline-flex items-center gap-2"><BellRing size={16} style={{ color: 'var(--color-accent)' }} /> Price alerts</span>}>
          {(data?.rules ?? []).length === 0 ? <Empty>No price alerts yet.</Empty> : (
            <ul>
              {data!.rules.map((r) => (
                <li key={r.id} className="flex items-center gap-3 py-2" style={line}>
                  <span className="flex-1 text-[14px]" style={{ color: 'var(--color-text)' }}>
                    {r.name} <span style={soft}>goes {r.direction}</span> <span className="jos-mono">{usd(r.price)}</span>
                  </span>
                  <button type="button" className="jos-btn h-8 px-2.5" onClick={() => void removeRule(r.id)} aria-label={`Remove alert for ${r.symbol}`}><Trash2 size={14} /></button>
                </li>
              ))}
            </ul>
          )}
          <form className="mt-3 flex items-center gap-2 flex-wrap" onSubmit={(e) => { e.preventDefault(); void addRule(); }}>
            <select className="jos-input h-9 w-36" value={rule.symbol} onChange={(e) => setRule({ ...rule, symbol: e.target.value })} aria-label="Alert symbol">
              <option value="">Pick one…</option>
              {items.map((q) => <option key={`${q.kind}:${q.symbol}`} value={q.symbol}>{q.symbol}</option>)}
            </select>
            <select className="jos-input h-9 w-36" value={rule.direction} onChange={(e) => setRule({ ...rule, direction: e.target.value as 'above' | 'below' })} aria-label="Direction">
              <option value="above">goes above</option>
              <option value="below">goes below</option>
            </select>
            <input className="jos-input h-9 w-32 jos-mono" type="number" min={0} step="any" placeholder="Price $" value={rule.price} onChange={(e) => setRule({ ...rule, price: e.target.value })} aria-label="Alert price" />
            <button type="submit" className="jos-btn h-9" disabled={!rule.symbol || !(Number(rule.price) > 0)}>Add alert</button>
          </form>
          {status && (
            <label className="mt-4 pt-4 flex items-center justify-between gap-4" style={line}>
              <span className="text-[14px]" style={soft}>
                Also pop up when anything moves this much in a day
                <span className="block text-[12px]" style={muted}>0 turns it off.</span>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <input
                  className="jos-input h-9 w-20 jos-mono text-right"
                  type="number"
                  min={0}
                  max={50}
                  step={0.5}
                  defaultValue={status.move_alert}
                  aria-label="Daily move alert percent"
                  onBlur={(e) => {
                    const n = Math.max(0, Math.min(50, Number(e.target.value) || 0));
                    if (n !== status.move_alert) void saveMove(n);
                  }}
                />
                <span style={muted}>%</span>
              </span>
            </label>
          )}
          {status?.has_stock_key && (
            <div className="mt-4 pt-4 flex items-center justify-between gap-4 flex-wrap" style={line}>
              <span className="text-[14px]" style={soft}>
                Pop up for news about your stocks
                <span className="block text-[12px]" style={muted}>From the last day. Research only, never advice.</span>
              </span>
              <Segmented
                value={status.news_alert ?? 'confirmed'}
                options={[
                  { id: 'confirmed', label: 'Confirmed only' },
                  { id: 'reported', label: 'Reported too' },
                  { id: 'off', label: 'Off' },
                ]}
                onChange={(v) => void saveNews(v)}
              />
            </div>
          )}
        </Panel>

        <Panel title={<span className="inline-flex items-center gap-2"><Mic size={16} style={{ color: 'var(--color-accent)' }} /> Ask Alfred</span>}>
          <ul className="grid gap-1.5 text-[14px]" style={soft}>
            <li>“How's my watchlist doing?”</li>
            <li>“Tell me about Nvidia: what are analysts saying?”</li>
            <li>“Why is Solana down today?”</li>
            <li>“Let me know if Bitcoin goes below 40,000.”</li>
            <li>“Add Apple to my watchlist.”</li>
            <li>“Write me a report on Microsoft.”</li>
            <li>“What's Apple's RSI? Does it pass my Sharia screen?”</li>
            <li>“How's my portfolio split?”</li>
          </ul>
          <p className="mt-3 text-[13px]" style={muted}>Your biggest movers are part of the morning briefing.</p>
          {briefAt !== null && (
            <label className="mt-3 pt-3 flex items-center justify-between gap-4" style={line}>
              <span className="text-[14px]" style={soft}>
                Daily briefing pop-up
                <span className="block text-[12px]" style={muted}>Clear it to turn off.</span>
              </span>
              <input className="jos-input h-9 w-32 jos-mono" type="time" value={briefAt} aria-label="Daily briefing time" onChange={(e) => setBriefAt(e.target.value)} onBlur={(e) => void saveBriefAt(e.target.value)} />
            </label>
          )}
          {status?.has_stock_key && (
            <div className="mt-3 pt-3 flex items-center justify-between gap-4" style={line}>
              <span className="text-[13px]" style={muted}>Stocks via your Finnhub key, kept only on this computer.</span>
              <button type="button" className="jos-btn" onClick={() => void forgetKey()}>Forget key</button>
            </div>
          )}
        </Panel>
      </div>

      <ResearchSettingsPanel id="research-settings" status={status} onStatus={setStatus} />
    </Page>
  );
}
