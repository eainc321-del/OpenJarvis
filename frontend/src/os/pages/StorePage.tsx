import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router';
import { AlertTriangle, ExternalLink, Mic, PackageCheck, RefreshCw, Undo2 } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type Overview, type Period, type Product, type StoreEntry, type StoreStatus } from '../modules/api';
import { StoreInsights } from '../modules/StoreInsights';
import { StoreSetup } from '../modules/StoreSetup';
import { useModules } from '../modules/state';
import { useProfile } from '../personal/profile';
import { Segmented } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

const PERIODS: { id: Period; label: string }[] = [
  { id: 'today', label: 'Today' },
  { id: 'yesterday', label: 'Yesterday' },
  { id: 'week', label: '7 days' },
  { id: 'month', label: '30 days' },
];

function useMoney(currency: string) {
  return useMemo(() => {
    let f: Intl.NumberFormat;
    try {
      f = new Intl.NumberFormat(undefined, { style: 'currency', currency });
    } catch {
      f = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    return (n: number | null | undefined) => (n === null || n === undefined ? '—' : f.format(n));
  }, [currency]);
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="jos-panel p-4 min-w-0">
      <div className="jos-label">{label}</div>
      <div className="mt-2 text-[26px] font-semibold tracking-tight jos-mono truncate" style={{ color: 'var(--color-text)' }}>{value}</div>
      {note && <div className="mt-1 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{note}</div>}
    </div>
  );
}

export function StorePage() {
  const navigate = useNavigate();
  const refreshModules = useModules((s) => s.refresh);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [status, setStatus] = useState<StoreStatus | null>(null);
  const [period, setPeriod] = useState<Period>('today');
  const [data, setData] = useState<Overview | null>(null);
  const [products, setProducts] = useState<Product[] | null>(null);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [briefAt, setBriefAt] = useState<string | null>(null);
  const [stores, setStores] = useState<StoreEntry[]>([]);
  const [store, setStore] = useState('');
  const current = stores.find((x) => x.key === store);
  const money = useMoney(current?.currency || status?.currency || 'USD');
  const loadStores = useCallback(() => modulesApi.stores().then((r) => {
    setStores(r.stores);
    setStore((k) => (r.stores.some((x) => x.key === k) ? k : ''));
  }).catch(() => setStores([])), []);

  useEffect(() => {
    modulesApi.storeStatus().then(setStatus).catch((e) => setError(errorText(e)));
    modulesApi.briefingTime().then((r) => setBriefAt(r.time)).catch(() => setBriefAt(null));
  }, []);

  const saveBriefAt = async (time: string) => {
    try {
      setBriefAt((await modulesApi.setBriefingTime(time)).time);
      toast.success(time ? `Daily briefing at ${time}` : 'Daily briefing pop-up off');
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const load = useCallback(async (p: Period, fresh = false, key = '') => {
    setLoading(true);
    setError('');
    try {
      if (fresh) await modulesApi.refresh();
      const [o, pr] = await Promise.all([modulesApi.overview(p, key), modulesApi.products('', key)]);
      setData(o);
      setProducts(pr.products);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (status?.connected) void load(period, false, store);
  }, [status?.connected, period, store, load]);

  useEffect(() => {
    if (status?.connected) void loadStores();
  }, [status?.connected, loadStores]);

  const connected = (s: StoreStatus) => {
    setStatus(s);
    void refreshModules();
    void reloadPrompts();
  };

  const disconnect = async () => {
    if (!window.confirm('Disconnect the store? Alfred forgets its keys; your shop is not changed.')) return;
    try {
      setStatus(await modulesApi.disconnect());
      setData(null);
      void refreshModules();
      void reloadPrompts();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const saveThreshold = async (n: number) => {
    try {
      setStatus(await modulesApi.storeSettings(n));
      void load(period);
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  if (!status) {
    return (
      <Page label="Business" title="Store">
        {error ? <p className="mt-6" style={{ color: 'var(--color-error)' }}>{error}</p> : <Empty>Loading…</Empty>}
      </Page>
    );
  }

  if (!status.connected) {
    return (
      <Page
        label="Business"
        title="Store"
        intro="Connect your Shopify store and Alfred keeps an eye on it: sales, orders to ship, stock and profit, on this page and by voice. Anything that changes your shop waits for your approval."
      >
        <StoreSetup status={status} onConnected={connected} />
      </Page>
    );
  }

  const sel = data?.selected;
  const shown = (products ?? []).filter((p) => !search.trim() || p.name.toLowerCase().includes(search.trim().toLowerCase()));

  return (
    <Page
      wide
      label="Business"
      title={current?.shop_name || status.shop_name || 'Store'}
      intro={
        <span className="inline-flex items-center gap-2 flex-wrap">
          <span className="jos-mono text-[13px]">{current?.shop || status.shop}</span>
          <a className="inline-flex items-center gap-1 text-[13px]" style={{ color: 'var(--color-accent)' }} href={`https://${current?.shop || status.shop}/admin`} target="_blank" rel="noreferrer">
            Shopify admin <ExternalLink size={12} />
          </a>
        </span>
      }
      actions={
        <>
          {stores.length > 1 && (
            <select className="jos-input h-9" aria-label="Store" value={store} onChange={(e) => setStore(e.target.value)}>
              {stores.map((x) => <option key={x.key} value={x.key}>{x.shop_name || x.shop}</option>)}
            </select>
          )}
          <Segmented<Period> value={period} options={PERIODS} onChange={setPeriod} />
          <button type="button" className="jos-btn" aria-label="Refresh" title="Refresh" onClick={() => void load(period, true, store)} disabled={loading}>
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          </button>
        </>
      }
    >
      {error && (
        <div role="alert" className="mt-5 flex items-start gap-3 p-4 rounded-xl text-[14px]" style={{ border: '1px solid rgba(224,138,138,0.3)', background: 'rgba(224,138,138,0.07)', color: 'var(--color-text-secondary)' }}>
          <AlertTriangle size={17} className="shrink-0 mt-0.5" style={{ color: 'var(--color-error)' }} />
          <span>{error}</span>
        </div>
      )}

      <div className="mt-6 grid gap-3 grid-cols-2 lg:grid-cols-5">
        <Tile label="Revenue" value={money(sel?.revenue)} note={sel?.period} />
        <Tile label="Orders" value={sel ? String(sel.orders) : '—'} />
        <Tile label="Average order" value={money(sel?.average_order)} />
        <Tile
          label="Gross profit"
          value={money(sel?.gross_profit)}
          note={sel && sel.gross_profit !== null ? `Before ads and fees${sel.profit_coverage < 1 ? `; ${Math.round(sel.profit_coverage * 100)}% of sales have a cost set` : ''}` : 'Add product costs in Shopify'}
        />
        <Tile label="Refunded" value={money(sel?.refunded)} />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.4fr_1fr] items-start">
        <Panel
          title={<span className="inline-flex items-center gap-2"><PackageCheck size={17} style={{ color: 'var(--color-accent)' }} /> To ship {data && <span className="jos-mono" style={{ color: 'var(--color-text-tertiary)' }}>{data.to_ship.length}</span>}</span>}
        >
          {!data ? <Empty>Loading…</Empty> : data.to_ship.length === 0 ? <Empty>Everything has shipped.</Empty> : (
            <ul className="grid">
              {data.to_ship.map((o) => (
                <li key={o.id} className="flex items-start gap-3 py-2.5" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                  <span className="jos-mono text-[14px] w-16 shrink-0" style={{ color: 'var(--color-text)' }}>{o.name}</span>
                  <span className="flex-1 min-w-0 text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>{o.items.join(', ')}</span>
                  <span className="text-[13px] shrink-0" style={{ color: o.late ? 'var(--color-warning)' : 'var(--color-text-tertiary)' }}>
                    {o.late ? `Late · ${Math.floor(o.age_days)} days` : o.age_days < 1 ? 'Today' : `${Math.floor(o.age_days)} day${Math.floor(o.age_days) === 1 ? '' : 's'}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
            Tell Alfred the tracking number (“Order 1042 shipped with YunExpress, tracking YT123”) and he’ll put it in Approvals for you to confirm.
          </p>
        </Panel>

        <div className="grid gap-5">
          <Panel title="Best sellers" aside={<span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{sel?.period}</span>}>
            {!sel ? <Empty>Loading…</Empty> : sel.best_sellers.length === 0 ? <Empty>No sales in this period.</Empty> : (
              <ul>
                {sel.best_sellers.map((b) => (
                  <li key={b.title} className="flex items-center gap-3 py-2" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <span className="flex-1 min-w-0 truncate text-[14px]" style={{ color: 'var(--color-text)' }}>{b.title}</span>
                    <span className="jos-mono text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{b.units} sold</span>
                    <span className="jos-mono text-[14px] w-24 text-right" style={{ color: 'var(--color-text-secondary)' }}>{money(b.sales)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title={<span className="inline-flex items-center gap-2"><AlertTriangle size={16} style={{ color: 'var(--color-warning)' }} /> Low stock</span>}>
            {!data ? <Empty>Loading…</Empty> : data.low_stock.length === 0 ? <Empty>Nothing is running low.</Empty> : (
              <ul>
                {data.low_stock.map((p) => (
                  <li key={p.variant_id} className="flex items-center gap-3 py-2" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <span className="flex-1 min-w-0 truncate text-[14px]" style={{ color: 'var(--color-text)' }}>{p.name}</span>
                    <span className="jos-mono text-[14px]" style={{ color: p.stock === 0 ? 'var(--color-error)' : 'var(--color-warning)' }}>{p.stock === 0 ? 'Sold out' : `${p.stock} left`}</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title={<span className="inline-flex items-center gap-2"><Undo2 size={16} style={{ color: 'var(--color-accent)' }} /> Returns</span>}>
            {!data ? <Empty>Loading…</Empty> : data.returns.length === 0 ? <Empty>No open return requests.</Empty> : (
              <ul>
                {data.returns.map((r) => (
                  <li key={r.id} className="flex items-center gap-3 py-2 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <span className="jos-mono" style={{ color: 'var(--color-text)' }}>{r.name}</span>
                    <span style={{ color: 'var(--color-text-secondary)' }}>{r.status === 'IN_PROGRESS' ? 'Return in progress' : 'Return requested'}</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>

      <Panel
        className="mt-5"
        title="Products and margins"
        aside={<input className="jos-input h-9 max-w-[240px]" placeholder="Search products" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search products" />}
      >
        {!products ? <Empty>Loading…</Empty> : shown.length === 0 ? <Empty>No products match.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-[14px]">
              <thead>
                <tr className="text-left" style={{ color: 'var(--color-text-tertiary)' }}>
                  <th className="font-normal py-2 pr-3">Product</th>
                  <th className="font-normal py-2 px-3 text-right">Price</th>
                  <th className="font-normal py-2 px-3 text-right">Cost</th>
                  <th className="font-normal py-2 px-3 text-right">Margin</th>
                  <th className="font-normal py-2 pl-3 text-right">Stock</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((p) => (
                  <tr key={p.variant_id} style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <td className="py-2 pr-3" style={{ color: p.status === 'ACTIVE' ? 'var(--color-text)' : 'var(--color-text-tertiary)' }}>
                      {p.name}{p.status !== 'ACTIVE' && <span className="ml-2 text-[12px]">({p.status.toLowerCase()})</span>}
                    </td>
                    <td className="py-2 px-3 text-right jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{money(p.price)}</td>
                    <td className="py-2 px-3 text-right jos-mono" style={{ color: 'var(--color-text-tertiary)' }}>{money(p.cost)}</td>
                    <td className="py-2 px-3 text-right jos-mono" style={{ color: p.margin_pct === null ? 'var(--color-text-tertiary)' : p.margin_pct < 30 ? 'var(--color-warning)' : 'var(--color-success)' }}>
                      {p.margin_pct === null ? 'No cost set' : `${p.margin_pct}%`}
                    </td>
                    <td className="py-2 pl-3 text-right jos-mono" style={{ color: 'var(--color-text-secondary)' }}>{p.tracked ? p.stock : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <StoreInsights store={store} stores={stores} onStoresChanged={() => void loadStores()} />

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Panel title={<span className="inline-flex items-center gap-2"><Mic size={16} style={{ color: 'var(--color-accent)' }} /> Ask Alfred</span>}>
          <ul className="grid gap-1.5 text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
            <li>“How’s the store doing today?”</li>
            <li>“Which orders still need shipping?”</li>
            <li>“What’s my margin on the star projector?”</li>
            <li>“Make a 15% discount code for the weekend.”</li>
            <li>“I restocked the roller, set it to 40.” … “Yes, approve it.”</li>
          </ul>
          <button type="button" className="jos-btn mt-4" onClick={() => navigate('/approvals')}>Open Approvals</button>
        </Panel>
        <Panel title="Store settings">
          <label className="flex items-center justify-between gap-4 py-1">
            <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>Warn me when stock is at or below</span>
            <input
              className="jos-input h-9 w-24 jos-mono text-right"
              type="number"
              min={0}
              max={10000}
              defaultValue={status.low_stock_threshold}
              aria-label="Low stock threshold"
              onBlur={(e) => {
                const n = Math.max(0, Math.min(10000, Math.round(Number(e.target.value) || 0)));
                if (n !== status.low_stock_threshold) void saveThreshold(n);
              }}
            />
          </label>
          {briefAt !== null && (
            <label className="flex items-center justify-between gap-4 py-1 mt-2">
              <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
                Daily briefing pop-up
                <span className="block text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Or as soon as your PC is on after that time. Clear it to turn off.</span>
              </span>
              <input
                className="jos-input h-9 w-32 jos-mono"
                type="time"
                value={briefAt}
                aria-label="Daily briefing time"
                onChange={(e) => setBriefAt(e.target.value)}
                onBlur={(e) => void saveBriefAt(e.target.value)}
              />
            </label>
          )}
          <div className="mt-4 flex items-center justify-between gap-4 pt-4" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
            <span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>Connected with {status.method === 'token' ? 'an access token' : 'a Shopify app'}. Keys are kept only on this computer.</span>
            <button type="button" className="jos-btn" onClick={() => void disconnect()}>Disconnect</button>
          </div>
        </Panel>
      </div>
    </Page>
  );
}
