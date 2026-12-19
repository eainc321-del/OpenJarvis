// jarvis-os: research settings: the free price-history key, the contact the
// SEC asks for, and the owner's Sharia screening criteria.
import { useEffect, useState } from 'react';
import { ExternalLink, Settings2 } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type MarketsStatus, type ResearchSettings, type ScreenSettings } from '../modules/api';
import { Toggle } from '../ui/form';
import { Empty, Panel, errorText } from '../ui/page';

const muted = { color: 'var(--color-text-tertiary)' };
const soft = { color: 'var(--color-text-secondary)' };
const line = { borderTop: '1px solid var(--color-border-subtle)' };
const link = { color: 'var(--color-accent)' };

const LIMITS: [keyof ScreenSettings, string][] = [
  ['debt', 'Debt'],
  ['cash', 'Cash and interest-bearing investments'],
  ['receivables', 'Receivables'],
  ['impure_income', 'Non-compliant income'],
];

export function ResearchSettingsPanel({ status, onStatus, id }: { status: MarketsStatus | null; onStatus: (s: MarketsStatus) => void; id?: string }) {
  const [rs, setRs] = useState<ResearchSettings | null>(null);
  const [key, setKey] = useState('');
  const [contact, setContact] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    modulesApi
      .researchSettings()
      .then((r) => {
        setRs(r);
        setContact(r.sec_contact);
      })
      .catch((e) => setError(errorText(e)));
  }, []);

  const saveKey = async (value: string) => {
    setBusy(true);
    try {
      onStatus(await modulesApi.setHistoryKey(value));
      setKey('');
      toast.success(value ? 'Price history is on' : 'Key forgotten');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const save = async (body: { sec_contact?: string; screening?: Partial<ScreenSettings> }) => {
    try {
      const r = await modulesApi.setResearchSettings(body);
      setRs(r);
      return true;
    } catch (e) {
      toast.error(errorText(e));
      return false;
    }
  };

  const sc = rs?.screening;
  const screening = (patch: Partial<ScreenSettings>) => sc && void save({ screening: { ...sc, ...patch } });

  return (
    <Panel className="mt-5" title={<span id={id} className="inline-flex items-center gap-2"><Settings2 size={16} style={{ color: 'var(--color-accent)' }} /> Research settings</span>}>
      {error && <p className="text-[14px]" style={{ color: 'var(--color-error)' }}>{error}</p>}
      {!rs && !error && <Empty>Loading…</Empty>}
      {rs && sc && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="grid gap-5 content-start">
            <div>
              <div className="jos-label">Price history for charts (stocks, funds, currencies)</div>
              {status?.has_history_key ? (
                <div className="mt-2 flex items-center justify-between gap-3">
                  <span className="text-[14px]" style={soft}>On, with your Twelve Data key (kept only on this computer).</span>
                  <button type="button" className="jos-btn" disabled={busy} onClick={() => { if (window.confirm('Forget the Twelve Data key? Stock charts stop until you add one again.')) void saveKey(''); }}>Forget key</button>
                </div>
              ) : (
                <>
                  <ol className="mt-2 grid gap-1 text-[14px] list-decimal pl-5" style={soft}>
                    <li>Sign up free at <a href="https://twelvedata.com/register" target="_blank" rel="noreferrer" style={link}>twelvedata.com <ExternalLink size={11} className="inline" /></a> (the free plan is for personal use).</li>
                    <li>Copy the API key from your dashboard and paste it here.</li>
                  </ol>
                  <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (key.trim()) void saveKey(key.trim()); }}>
                    <input className="jos-input h-10 flex-1 jos-mono" type="password" autoComplete="off" placeholder="Twelve Data API key" value={key} onChange={(e) => setKey(e.target.value)} aria-label="Twelve Data API key" />
                    <button type="submit" className="jos-btn jos-btn-primary" disabled={busy || !key.trim()}>{busy ? 'Checking…' : 'Save'}</button>
                  </form>
                  <p className="mt-1 text-[12px]" style={muted}>Crypto charts work without it. Free plan: 8 requests a minute, 800 a day; ALFRED keeps each chart for 6 hours.</p>
                </>
              )}
            </div>
            <div style={line} className="pt-4">
              <div className="jos-label">Company filings (SEC EDGAR, free)</div>
              <p className="mt-1 text-[14px]" style={soft}>The SEC asks programs that read its filings to give a contact email. It's sent only to sec.gov.</p>
              <form className="mt-2 flex gap-2" onSubmit={async (e) => { e.preventDefault(); if (await save({ sec_contact: contact.trim() })) toast.success(contact.trim() ? 'Saved' : 'Cleared'); }}>
                <input className="jos-input h-10 flex-1" type="email" placeholder="you@example.com" value={contact} onChange={(e) => setContact(e.target.value)} aria-label="Contact email for the SEC" />
                <button type="submit" className="jos-btn" disabled={contact.trim() === rs.sec_contact}>Save</button>
              </form>
            </div>
          </div>

          <div className="grid gap-3 content-start">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="jos-label">Sharia screening</div>
                <p className="text-[13px]" style={muted}>When on, the result goes into reports. A screen, not a ruling.</p>
              </div>
              <Toggle label="Sharia screening" checked={sc.enabled} onChange={(v) => screening({ enabled: v })} />
            </div>
            <label className="grid gap-1">
              <span className="text-[13px]" style={soft}>Standard</span>
              <select className="jos-input h-9" value={sc.standard} aria-label="Screening standard" onChange={(e) => void save({ screening: { standard: e.target.value, enabled: sc.enabled, exclude: sc.exclude } })}>
                {Object.entries(rs.standards).map(([k, s]) => <option key={k} value={k}>{s.name}</option>)}
              </select>
              <span className="text-[12px]" style={muted}>{rs.standards[sc.standard]?.about} Picking a standard resets the limits to its own.</span>
            </label>
            <div className="grid grid-cols-2 gap-2">
              {LIMITS.map(([k, label]) => (
                <label key={k} className="grid gap-1">
                  <span className="text-[12px]" style={soft}>{label} under (%)</span>
                  <input
                    key={`${sc.standard}${String(sc[k])}`}
                    className="jos-input h-9 jos-mono"
                    type="number"
                    min={0}
                    max={100}
                    step="any"
                    placeholder="not used"
                    defaultValue={sc[k] === null ? '' : String(sc[k])}
                    aria-label={`${label} limit percent`}
                    onBlur={(e) => {
                      const v = e.target.value.trim() === '' ? null : Math.max(0, Math.min(100, Number(e.target.value)));
                      if (v !== sc[k]) screening({ [k]: v } as Partial<ScreenSettings>);
                    }}
                  />
                </label>
              ))}
            </div>
            <label className="grid gap-1">
              <span className="text-[13px]" style={soft}>Divide the ratios by</span>
              <select className="jos-input h-9" value={sc.divide_by} aria-label="Divide ratios by" onChange={(e) => screening({ divide_by: e.target.value as ScreenSettings['divide_by'] })}>
                <option value="market_cap">Market value</option>
                <option value="assets">Total assets</option>
              </select>
            </label>
            <fieldset>
              <legend className="text-[13px]" style={soft}>Excluded businesses</legend>
              <div className="mt-1 grid grid-cols-2 gap-1">
                {Object.entries(rs.exclusions).map(([k, label]) => (
                  <label key={k} className="inline-flex items-center gap-2 text-[13px]" style={soft}>
                    <input
                      type="checkbox"
                      checked={sc.exclude.includes(k)}
                      onChange={(e) => screening({ exclude: e.target.checked ? [...sc.exclude, k] : sc.exclude.filter((x) => x !== k) })}
                    />
                    {label}
                  </label>
                ))}
              </div>
            </fieldset>
          </div>
        </div>
      )}
    </Panel>
  );
}
