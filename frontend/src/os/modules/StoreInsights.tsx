// jarvis-os: the Store page's business view (ADR 0016): net profit with its gaps
// named, store comparison week over week, ad spend entered by hand, payouts and
// ideas from recent orders. Every figure comes from the shop; nothing is guessed.
import { useCallback, useEffect, useState } from 'react';
import { Lightbulb, Plus, Trash2, TrendingDown, TrendingUp } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type AdEntry, type Comparison, type Opportunities, type Profit, type StoreEntry } from './api';
import { Segmented } from '../ui/form';
import { Empty, Panel, errorText } from '../ui/page';

type P = 'week' | 'month';

function fmt(n: number | null | undefined, currency = 'USD'): string {
  if (n === null || n === undefined) return '—';
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(n);
  } catch {
    return n.toFixed(2);
  }
}

function Change({ pct }: { pct: number | null | undefined }) {
  if (pct === null || pct === undefined) return <span style={{ color: 'var(--color-text-tertiary)' }}>—</span>;
  const up = pct >= 0;
  return (
    <span className="inline-flex items-center gap-1 jos-mono" style={{ color: up ? 'var(--color-success)' : 'var(--color-warning)' }}>
      {up ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
      {up ? '+' : ''}{pct}%
    </span>
  );
}

function ProfitPanel({ profit }: { profit: Profit | null }) {
  const c = profit?.currency || 'USD';
  const rows: [string, number | undefined, boolean][] = profit
    ? [
        ['Item sales', profit.item_sales, false],
        ['Refunds', profit.refunds, true],
        ['Cost of items', profit.cost_of_items, true],
        ['Payment fees', profit.fees, true],
        ['Ad spend', profit.ad_spend, true],
      ]
    : [];
  return (
    <Panel
      title="Net profit"
      aside={profit && <span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{profit.from} to {profit.to} · {profit.orders} orders</span>}
    >
      {!profit ? <Empty>Loading…</Empty> : (
        <>
          <ul>
            {rows.map(([label, v, minus]) => (
              <li key={label} className="flex justify-between py-1.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <span style={{ color: 'var(--color-text-secondary)' }}>{minus ? '− ' : ''}{label}</span>
                <span className="jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{fmt(v, c)}</span>
              </li>
            ))}
            <li className="flex justify-between py-2 text-[16px] font-semibold" style={{ borderTop: '1px solid var(--color-border)' }}>
              <span style={{ color: 'var(--color-text)' }}>Net profit{profit.incomplete.length > 0 && <span className="ml-2 text-[11px] font-normal px-1.5 py-0.5 rounded" style={{ background: 'rgba(230,190,120,0.15)', color: 'var(--color-warning)' }}>incomplete</span>}</span>
              <span className="jos-mono" style={{ color: profit.net_profit >= 0 ? 'var(--color-text)' : 'var(--color-error)' }}>
                {fmt(profit.net_profit, c)}{profit.margin_pct !== null && <span className="ml-2 text-[13px] font-normal" style={{ color: 'var(--color-text-tertiary)' }}>{profit.margin_pct}%</span>}
              </span>
            </li>
          </ul>
          {profit.incomplete.length > 0 && (
            <ul className="mt-2 text-[13px] grid gap-1" style={{ color: 'var(--color-warning)' }}>
              {profit.incomplete.map((r) => <li key={r}>{r}</li>)}
            </ul>
          )}
        </>
      )}
    </Panel>
  );
}

function ComparePanel({ data }: { data: Comparison | null }) {
  if (!data || data.stores.length < 2) return null;
  return (
    <Panel title="Your stores side by side" aside={<span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>change vs the {data.period} before</span>}>
      <div className="overflow-x-auto">
        <table className="w-full text-[14px]">
          <thead>
            <tr className="text-left" style={{ color: 'var(--color-text-tertiary)' }}>
              <th className="font-normal py-2 pr-3">Store</th>
              <th className="font-normal py-2 px-3 text-right">Orders</th>
              <th className="font-normal py-2 px-3 text-right">Sales</th>
              <th className="font-normal py-2 px-3 text-right">Change</th>
              <th className="font-normal py-2 px-3 text-right">Net profit</th>
              <th className="font-normal py-2 pl-3 text-right">Change</th>
            </tr>
          </thead>
          <tbody>
            {data.stores.map((r) => (
              <tr key={r.key} style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <td className="py-2 pr-3" style={{ color: 'var(--color-text)' }}>
                  {r.store}
                  {r.incomplete && r.incomplete.length > 0 && <span className="ml-2 text-[11px]" style={{ color: 'var(--color-warning)' }} title={r.incomplete.join(' ')}>incomplete</span>}
                </td>
                {r.error ? (
                  <td colSpan={5} className="py-2 px-3 text-right text-[13px]" style={{ color: 'var(--color-error)' }}>{r.error}</td>
                ) : (
                  <>
                    <td className="py-2 px-3 text-right jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{r.orders}</td>
                    <td className="py-2 px-3 text-right jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{fmt(r.item_sales, r.currency)}</td>
                    <td className="py-2 px-3 text-right"><Change pct={r.sales_change_pct} /></td>
                    <td className="py-2 px-3 text-right jos-mono" style={{ color: 'var(--color-text)' }}>{fmt(r.net_profit, r.currency)}</td>
                    <td className="py-2 pl-3 text-right"><Change pct={r.net_change_pct} /></td>
                  </>
                )}
              </tr>
            ))}
            {data.total && (
              <tr style={{ borderTop: '1px solid var(--color-border)' }}>
                <td className="py-2 pr-3 font-semibold" style={{ color: 'var(--color-text)' }}>Total{data.total.incomplete && <span className="ml-2 text-[11px] font-normal" style={{ color: 'var(--color-warning)' }}>incomplete</span>}</td>
                <td className="py-2 px-3 text-right jos-mono">{data.total.orders}</td>
                <td className="py-2 px-3 text-right jos-mono">{fmt(data.total.item_sales, data.stores[0]?.currency)}</td>
                <td />
                <td className="py-2 px-3 text-right jos-mono font-semibold">{fmt(data.total.net_profit, data.stores[0]?.currency)}</td>
                <td />
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {data.mixed_currencies && <p className="mt-2 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>No total: the stores use different currencies.</p>}
    </Panel>
  );
}

function AdSpendPanel({ stores, onChanged }: { stores: StoreEntry[]; onChanged: () => void }) {
  const [entries, setEntries] = useState<AdEntry[] | null>(null);
  const [platforms, setPlatforms] = useState<string[]>(['meta', 'tiktok', 'google', 'other']);
  const today = new Date().toISOString().slice(0, 10);
  const [form, setForm] = useState({ store: '', platform: 'meta', start: today, end: today, amount: '' });
  const load = useCallback(() => modulesApi.adSpend().then((r) => { setEntries(r.entries); setPlatforms(r.platforms); }).catch((e) => toast.error(errorText(e))), []);
  useEffect(() => { void load(); }, [load]);
  const add = async () => {
    try {
      const r = await modulesApi.addAdSpend({ ...form, amount: Number(form.amount) });
      setEntries(r.entries);
      setForm({ ...form, amount: '' });
      onChanged();
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  const remove = async (id: string) => {
    try {
      setEntries((await modulesApi.deleteAdSpend(id)).entries);
      onChanged();
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  return (
    <Panel title="Ad spend" aside={<span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Entered by hand; spread evenly over its days</span>}>
      <div className="flex flex-wrap gap-2 items-end">
        {stores.length > 1 && (
          <select className="jos-input h-9" aria-label="Store" value={form.store} onChange={(e) => setForm({ ...form, store: e.target.value })}>
            {stores.map((s) => <option key={s.key} value={s.key}>{s.shop_name || s.shop}</option>)}
          </select>
        )}
        <select className="jos-input h-9 capitalize" aria-label="Platform" value={form.platform} onChange={(e) => setForm({ ...form, platform: e.target.value })}>
          {platforms.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
        <input className="jos-input h-9 w-36" type="date" aria-label="From" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} />
        <input className="jos-input h-9 w-36" type="date" aria-label="To" value={form.end} onChange={(e) => setForm({ ...form, end: e.target.value })} />
        <input className="jos-input h-9 w-28 jos-mono text-right" type="number" min={0} step="0.01" placeholder="Amount" aria-label="Amount" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
        <button type="button" className="jos-btn h-9" disabled={!form.amount || Number(form.amount) <= 0} onClick={() => void add()}><Plus size={15} /> Add</button>
      </div>
      {!entries ? <Empty>Loading…</Empty> : entries.length === 0 ? <Empty>No ad spend entered. Net profit is marked incomplete until you add it.</Empty> : (
        <ul className="mt-3">
          {entries.map((e) => (
            <li key={e.id} className="flex items-center gap-3 py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
              <span className="capitalize w-16" style={{ color: 'var(--color-text)' }}>{e.platform}</span>
              <span className="flex-1 jos-mono text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{e.start} to {e.end}{stores.length > 1 && e.store_name ? ` · ${e.store_name}` : ''}</span>
              <span className="jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{fmt(e.amount)}</span>
              <button type="button" className="jos-btn h-8 w-8 p-0 justify-center" aria-label="Remove" onClick={() => void remove(e.id)}><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function IdeasPanel({ data }: { data: Opportunities | null }) {
  const groups: [string, { key: string; title: string; why: string; good?: boolean }[]][] = data
    ? [
        ['Selling more', data.rising.map((r) => ({ key: r.product, title: r.product, why: r.why, good: true }))],
        ['Selling less', data.falling.map((r) => ({ key: r.product, title: r.product, why: r.why }))],
        ['Low margin', data.low_margin.map((r) => ({ key: r.product, title: `${r.product} · ${r.margin_pct}%`, why: r.why }))],
        ['Bundle ideas', data.bundles.map((b) => ({ key: b.products.join('+'), title: b.products.join(' + '), why: b.why, good: true }))],
        ['Multipack ideas', data.multipacks.map((m) => ({ key: m.product, title: m.product, why: m.why, good: true }))],
      ]
    : [];
  const any = groups.some(([, items]) => items.length > 0);
  return (
    <Panel title={<span className="inline-flex items-center gap-2"><Lightbulb size={16} style={{ color: 'var(--color-accent)' }} /> Ideas from your orders</span>} aside={data && <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{data.based_on}</span>}>
      {!data ? <Empty>Loading…</Empty> : !any ? <Empty>Nothing stands out yet.</Empty> : (
        <div className="grid gap-3">
          {groups.filter(([, items]) => items.length).map(([label, items]) => (
            <div key={label}>
              <div className="jos-label mb-1">{label}</div>
              <ul>
                {items.map((i) => (
                  <li key={i.key} className="py-1.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <span style={{ color: 'var(--color-text)' }}>{i.title}</span>
                    <span className="block text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{i.why}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

export function StoreInsights({ store, stores, onStoresChanged }: { store: string; stores: StoreEntry[]; onStoresChanged: () => void }) {
  const [period, setPeriod] = useState<P>('week');
  const [profit, setProfit] = useState<Profit | null>(null);
  const [compare, setCompare] = useState<Comparison | null>(null);
  const [ideas, setIdeas] = useState<Opportunities | null>(null);
  const [payouts, setPayouts] = useState<Awaited<ReturnType<typeof modulesApi.payouts>> | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ shop: '', client_id: '', client_secret: '' });

  const load = useCallback(() => {
    setProfit(null);
    modulesApi.profit(period, store).then(setProfit).catch((e) => toast.error(errorText(e)));
    modulesApi.compare(period).then(setCompare).catch(() => setCompare(null));
  }, [period, store]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    setIdeas(null);
    setPayouts(null);
    modulesApi.opportunities(store).then(setIdeas).catch(() => setIdeas(null));
    modulesApi.payouts(store).then(setPayouts).catch((e) => setPayouts({ available: false, message: errorText(e) }));
  }, [store]);

  const addStore = async () => {
    try {
      await modulesApi.addStore(form);
      setForm({ shop: '', client_id: '', client_secret: '' });
      setAdding(false);
      onStoresChanged();
      toast.success('Store added');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  return (
    <div className="mt-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="jos-label">Business view</div>
          <h2 className="mt-1 text-[20px] font-semibold" style={{ color: 'var(--color-text)' }}>Profit, stores and ideas</h2>
        </div>
        <Segmented<P> value={period} options={[{ id: 'week', label: '7 days' }, { id: 'month', label: '30 days' }]} onChange={setPeriod} />
      </div>
      <div className="mt-4 grid gap-5 lg:grid-cols-2 items-start">
        <ProfitPanel profit={profit} />
        <div className="grid gap-5">
          <ComparePanel data={compare} />
          <Panel title="Payouts">
            {!payouts ? <Empty>Loading…</Empty> : !payouts.available ? (
              <p className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{payouts.message}</p>
            ) : payouts.payouts && payouts.payouts.length ? (
              <ul>
                {payouts.payouts.slice(0, 6).map((p, i) => (
                  <li key={i} className="flex justify-between py-1.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <span style={{ color: 'var(--color-text-secondary)' }}>{new Date(p.date).toLocaleDateString()} · {p.status}</span>
                    <span className="jos-mono" style={{ color: 'var(--color-text)' }}>{fmt(p.amount, p.currency)}</span>
                  </li>
                ))}
              </ul>
            ) : <Empty>No payouts yet.</Empty>}
          </Panel>
        </div>
        <AdSpendPanel stores={stores} onChanged={load} />
        <IdeasPanel data={ideas} />
        <Panel title="Stores in this workspace">
          <ul>
            {stores.map((s) => (
              <li key={s.key} className="flex items-center gap-3 py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <span className="flex-1 min-w-0 truncate" style={{ color: 'var(--color-text)' }}>{s.shop_name || s.shop}<span className="block text-[12px] jos-mono" style={{ color: 'var(--color-text-tertiary)' }}>{s.shop}</span></span>
                {s.key ? (
                  <button type="button" className="jos-btn h-8 text-[13px]" onClick={() => {
                    if (window.confirm(`Remove ${s.shop_name || s.shop}? ALFRED forgets its keys and ad spend; the shop isn't changed.`)) {
                      void modulesApi.removeStore(s.key).then(onStoresChanged).catch((e) => toast.error(errorText(e)));
                    }
                  }}>Remove</button>
                ) : <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>main store</span>}
              </li>
            ))}
          </ul>
          {adding ? (
            <div className="mt-3 grid gap-2">
              <input className="jos-input h-9" placeholder="your-store.myshopify.com" value={form.shop} onChange={(e) => setForm({ ...form, shop: e.target.value })} />
              <input className="jos-input h-9 jos-mono" placeholder="Client ID" value={form.client_id} onChange={(e) => setForm({ ...form, client_id: e.target.value })} autoComplete="off" />
              <input className="jos-input h-9 jos-mono" type="password" placeholder="Client secret" value={form.client_secret} onChange={(e) => setForm({ ...form, client_secret: e.target.value })} autoComplete="off" />
              <div className="flex gap-2">
                <button type="button" className="jos-btn jos-btn-primary" disabled={!form.shop || !form.client_id || !form.client_secret} onClick={() => void addStore()}>Check and add</button>
                <button type="button" className="jos-btn" onClick={() => setAdding(false)}>Cancel</button>
              </div>
              <p className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Same steps as the first store: an app in that store's Dev Dashboard. Up to 5 stores.</p>
            </div>
          ) : (
            <button type="button" className="jos-btn mt-3" onClick={() => setAdding(true)}><Plus size={15} /> Add another store</button>
          )}
        </Panel>
      </div>
    </div>
  );
}
