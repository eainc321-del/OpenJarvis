// jarvis-os: holdings the owner types in or imports from a CSV. ALFRED reads
// prices for them; it can't buy, sell or move anything.
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Briefcase, Trash2, Upload } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type Portfolio } from '../modules/api';
import { Empty, Panel, errorText } from '../ui/page';
import { pct, usd } from './format';

const muted = { color: 'var(--color-text-tertiary)' };
const soft = { color: 'var(--color-text-secondary)' };
const ink = { color: 'var(--color-text)' };
const line = { borderTop: '1px solid var(--color-border-subtle)' };

function Gain({ v, p }: { v: number | null; p?: number | null }) {
  if (v === null) return <span style={muted}>—</span>;
  const color = v > 0 ? 'var(--color-success)' : v < 0 ? 'var(--color-error)' : 'var(--color-text-tertiary)';
  return (
    <span style={{ color }}>
      {v > 0 ? '+' : v < 0 ? '−' : ''}{usd(Math.abs(v))}
      {p !== undefined && p !== null && <span className="ml-1 text-[12px]">({pct(p)})</span>}
    </span>
  );
}

export function PortfolioPanel() {
  const [p, setP] = useState<Portfolio | null>(null);
  const [error, setError] = useState('');
  const [form, setForm] = useState({ symbol: '', quantity: '', cost: '' });
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    modulesApi.portfolio().then(setP).catch((e) => setError(errorText(e)));
  }, []);

  const add = async () => {
    const q = Number(form.quantity);
    if (!form.symbol.trim() || !(q > 0)) return;
    setBusy(true);
    try {
      setP(await modulesApi.addHolding(form.symbol.trim(), q, form.cost ? Number(form.cost) : null));
      setForm({ symbol: '', quantity: '', cost: '' });
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const importFile = async (f: File) => {
    setBusy(true);
    try {
      const r = await modulesApi.importHoldings(await f.text());
      setP(r);
      setProblems(r.problems);
      toast.success(`Added ${r.added} holding${r.added === 1 ? '' : 's'}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
      if (file.current) file.current.value = '';
    }
  };

  const remove = async (id: string) => {
    try {
      setP(await modulesApi.removeHolding(id));
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const rows = p?.rows ?? [];
  return (
    <Panel
      className="mt-5"
      title={<span className="inline-flex items-center gap-2"><Briefcase size={16} style={{ color: 'var(--color-accent)' }} /> Portfolio <span className="text-[12px] font-normal" style={muted}>read-only</span></span>}
      aside={
        <>
          <input ref={file} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => e.target.files?.[0] && void importFile(e.target.files[0])} aria-label="CSV file of holdings" />
          <button type="button" className="jos-btn h-9" disabled={busy} onClick={() => file.current?.click()}><Upload size={14} /> Import CSV</button>
        </>
      }
    >
      {error && <p className="text-[14px]" style={{ color: 'var(--color-error)' }}>{error}</p>}
      {!p && !error ? <Empty>Loading…</Empty> : rows.length === 0 ? (
        <Empty>No holdings yet. Type them in below, or import a CSV with a symbol column and a quantity column (cost per unit is optional).</Empty>
      ) : (
        <>
          <div className="flex flex-wrap gap-x-8 gap-y-2 items-baseline">
            <div>
              <div className="text-[12px]" style={muted}>Value of what's priced</div>
              <div className="jos-mono text-[24px]" style={ink}>{usd(p!.total)}</div>
            </div>
            {p!.gain !== null && (
              <div>
                <div className="text-[12px]" style={muted}>Gain on what you paid</div>
                <div className="jos-mono text-[16px]"><Gain v={p!.gain} p={p!.basis ? (p!.gain / p!.basis) * 100 : null} /></div>
              </div>
            )}
            {Object.entries(p!.by_kind).map(([k, v]) => (
              <div key={k}>
                <div className="text-[12px]" style={muted}>{k === 'fx' ? 'Currency' : k[0].toUpperCase() + k.slice(1)}</div>
                <div className="jos-mono text-[14px]" style={soft}>{usd(v)}</div>
              </div>
            ))}
          </div>
          {p!.concentration.length > 0 && (
            <p className="mt-3 text-[13px] inline-flex items-center gap-1.5" style={{ color: 'var(--color-warning)' }}>
              <AlertTriangle size={14} /> {p!.concentration.join(' ')}
            </p>
          )}
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-[14px]">
              <thead>
                <tr className="text-right" style={muted}>
                  <th className="font-normal text-left py-2">Holding</th>
                  <th className="font-normal">Quantity</th>
                  <th className="font-normal">Price</th>
                  <th className="font-normal">Value</th>
                  <th className="font-normal">Share</th>
                  <th className="font-normal">Gain</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="text-right" style={line}>
                    <td className="text-left py-2">
                      <span className="jos-mono" style={ink}>{r.symbol}</span>
                      <span className="ml-2" style={soft}>{r.name !== r.symbol ? r.name : ''}</span>
                      {r.error && <div className="text-[12px]" style={{ color: 'var(--color-warning)' }}>{r.error}</div>}
                    </td>
                    <td className="jos-mono" style={ink}>{r.quantity.toLocaleString(undefined, { maximumFractionDigits: 8 })}</td>
                    <td className="jos-mono" style={ink}>{usd(r.price)}</td>
                    <td className="jos-mono" style={ink}>{usd(r.value)}</td>
                    <td className="jos-mono" style={soft}>{r.weight === null ? '—' : `${r.weight.toFixed(0)}%`}</td>
                    <td className="jos-mono"><Gain v={r.gain} p={r.gain_pct} /></td>
                    <td className="pl-3"><button type="button" className="jos-btn h-8 px-2.5" onClick={() => void remove(r.id)} aria-label={`Remove ${r.symbol}`}><Trash2 size={14} /></button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {p!.missing.length > 0 && <p className="mt-2 text-[12px]" style={{ color: 'var(--color-warning)' }}>No price right now for {p!.missing.join(', ')}; left out of the total.</p>}
        </>
      )}
      {problems.length > 0 && (
        <ul className="mt-3 text-[13px] list-disc pl-5" role="alert" style={{ color: 'var(--color-warning)' }}>
          {problems.map((x) => <li key={x}>{x}</li>)}
        </ul>
      )}
      <form className="mt-4 flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); void add(); }}>
        <input className="jos-input h-9 w-44" placeholder="AAPL, Bitcoin, gold…" value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value })} aria-label="Holding symbol" />
        <input className="jos-input h-9 w-28 jos-mono" type="number" min={0} step="any" placeholder="Quantity" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} aria-label="Quantity" />
        <input className="jos-input h-9 w-36 jos-mono" type="number" min={0} step="any" placeholder="Paid each $ (optional)" value={form.cost} onChange={(e) => setForm({ ...form, cost: e.target.value })} aria-label="Cost per unit" />
        <button type="submit" className="jos-btn h-9" disabled={busy || !form.symbol.trim() || !(Number(form.quantity) > 0)}>Add holding</button>
      </form>
      <p className="mt-2 text-[12px]" style={muted}>{p?.note ?? 'Entered by you; ALFRED reads prices only and can\'t trade.'} Kept only on this computer.</p>
    </Panel>
  );
}
