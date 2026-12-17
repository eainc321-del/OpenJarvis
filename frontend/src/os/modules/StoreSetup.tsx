// jarvis-os: connecting the owner's Shopify shop, step by step.
import { useState } from 'react';
import { Check, Copy, KeyRound, Lock } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type StoreStatus } from './api';
import { Segmented } from '../ui/form';
import { errorText } from '../ui/page';

type Method = 'app' | 'token';

const SCOPE_WHY: Record<string, string> = {
  read_orders: 'sales, orders and returns',
  read_products: 'products, prices and costs',
  write_products: 'price changes you approve',
  read_inventory: 'stock levels',
  write_inventory: 'stock changes you approve',
  read_locations: 'where your stock is kept',
  write_discounts: 'discount codes you approve',
  read_merchant_managed_fulfillment_orders: 'orders waiting to ship',
  write_merchant_managed_fulfillment_orders: 'marking orders shipped when you approve',
};

export function StoreSetup({ status, onConnected }: { status: StoreStatus; onConnected: (s: StoreStatus) => void }) {
  const [method, setMethod] = useState<Method>('app');
  const [shop, setShop] = useState(status.shop.replace(/\.myshopify\.com$/, ''));
  const [clientId, setClientId] = useState('');
  const [secret, setSecret] = useState('');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);

  const ready = shop.trim() !== '' && (method === 'app' ? clientId.trim() !== '' && secret.trim() !== '' : token.trim() !== '');

  const connect = async () => {
    setBusy(true);
    setError('');
    try {
      const s = await modulesApi.connect(
        method === 'app' ? { shop, client_id: clientId, client_secret: secret } : { shop, access_token: token },
      );
      toast.success(`Connected to ${s.shop_name || s.shop}`);
      onConnected(s);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const copyScopes = async () => {
    try {
      await navigator.clipboard.writeText(status.scopes.join(','));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error('Could not copy. Select the list and copy it instead.');
    }
  };

  const step = (n: number, title: string, body: React.ReactNode) => (
    <li className="flex gap-4 py-4" style={{ borderTop: n > 1 ? '1px solid var(--color-border-subtle)' : undefined }}>
      <span className="jos-mono grid place-items-center w-7 h-7 rounded-full shrink-0 text-[13px]" style={{ border: '1px solid var(--color-border)', color: 'var(--color-accent)' }}>{n}</span>
      <div className="min-w-0 flex-1">
        <div className="text-[15px] font-medium" style={{ color: 'var(--color-text)' }}>{title}</div>
        <div className="text-[14px] mt-1" style={{ color: 'var(--color-text-secondary)' }}>{body}</div>
      </div>
    </li>
  );

  return (
    <div className="mt-6 grid gap-5 lg:grid-cols-[1.25fr_1fr] items-start">
      <section className="jos-panel p-6">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <h2 className="text-[17px] font-semibold" style={{ color: 'var(--color-text)' }}>Connect your Shopify store</h2>
          <Segmented<Method>
            value={method}
            onChange={setMethod}
            options={[
              { id: 'app', label: 'Shopify app' },
              { id: 'token', label: 'Older access token' },
            ]}
          />
        </div>
        {method === 'app' ? (
          <ol className="mt-3">
            {step(1, 'Open the Dev Dashboard', (
              <>In your Shopify admin go to <b>Settings → Apps → Develop apps</b> and choose <b>Build apps in Dev Dashboard</b> (or go to dev.shopify.com). Sign in with the same account that owns the store.</>
            ))}
            {step(2, 'Create an app called “Alfred”', 'Choose Create app and name it Alfred. It is private to you; nothing is published.')}
            {step(3, 'Give it this access, then release', (
              <>
                On the app’s <b>Versions</b> page, create a version, add these Admin API access scopes, and choose <b>Release</b>.
                <div className="mt-2 rounded-lg p-3" style={{ background: 'var(--color-input-bg)', border: '1px solid var(--color-border)' }}>
                  <ul className="grid gap-1">
                    {status.scopes.map((s) => (
                      <li key={s} className="flex flex-wrap gap-x-2">
                        <span className="jos-mono text-[13px]" style={{ color: 'var(--color-text)' }}>{s}</span>
                        <span className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{SCOPE_WHY[s] ?? ''}</span>
                      </li>
                    ))}
                  </ul>
                  <button type="button" className="jos-btn mt-3 h-8" onClick={() => void copyScopes()}>
                    {copied ? <Check size={15} /> : <Copy size={15} />} {copied ? 'Copied' : 'Copy the list'}
                  </button>
                </div>
              </>
            ))}
            {step(4, 'Install it on your store', 'Choose Install app, pick your store, and approve the access.')}
            {step(5, 'Copy the Client ID and secret', 'They are on the app’s Settings page. Paste them on the right.')}
          </ol>
        ) : (
          <div className="mt-4 text-[14px] grid gap-2" style={{ color: 'var(--color-text-secondary)' }}>
            <p>If you made a custom app in your Shopify admin before 2026, it has an Admin API access token that starts with <span className="jos-mono">shpat_</span>. You can paste that instead.</p>
            <p>The token needs the same access as above. New apps can only be made in the Dev Dashboard, so use the Shopify app option if you don’t have one.</p>
          </div>
        )}
      </section>

      <section className="jos-panel p-6">
        <div className="flex items-center gap-2" style={{ color: 'var(--color-text)' }}>
          <KeyRound size={18} style={{ color: 'var(--color-accent)' }} />
          <h2 className="text-[17px] font-semibold">Your store’s details</h2>
        </div>
        <form className="mt-4 grid gap-4" onSubmit={(e) => { e.preventDefault(); if (ready) void connect(); }}>
          <label className="grid gap-1.5">
            <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>Store address</span>
            <div className="flex items-center gap-2">
              <input className="jos-input" placeholder="my-store" value={shop} onChange={(e) => setShop(e.target.value)} aria-label="Store address" autoComplete="off" />
              <span className="jos-mono text-[13px] shrink-0" style={{ color: 'var(--color-text-tertiary)' }}>.myshopify.com</span>
            </div>
          </label>
          {method === 'app' ? (
            <>
              <label className="grid gap-1.5">
                <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>Client ID</span>
                <input className="jos-input jos-mono" value={clientId} onChange={(e) => setClientId(e.target.value)} aria-label="Client ID" autoComplete="off" spellCheck={false} />
              </label>
              <label className="grid gap-1.5">
                <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>Client secret</span>
                <input className="jos-input jos-mono" type="password" value={secret} onChange={(e) => setSecret(e.target.value)} aria-label="Client secret" autoComplete="off" />
              </label>
            </>
          ) : (
            <label className="grid gap-1.5">
              <span className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>Admin API access token</span>
              <input className="jos-input jos-mono" type="password" placeholder="shpat_…" value={token} onChange={(e) => setToken(e.target.value)} aria-label="Access token" autoComplete="off" />
            </label>
          )}
          {error && (
            <p role="alert" className="text-[14px] rounded-lg p-3" style={{ color: 'var(--color-error)', background: 'rgba(224,138,138,0.08)', border: '1px solid rgba(224,138,138,0.25)' }}>{error}</p>
          )}
          <button type="submit" className="jos-btn jos-btn-primary" disabled={!ready || busy}>
            {busy ? 'Checking with Shopify…' : 'Connect'}
          </button>
          <p className="flex items-start gap-2 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
            <Lock size={14} className="shrink-0 mt-0.5" />
            Alfred checks the details with Shopify, then keeps them in a private file on this computer. They are never shown again or sent anywhere else.
          </p>
        </form>
      </section>
    </div>
  );
}
