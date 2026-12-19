import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { Bell, BellRing, Blocks, CandlestickChart, Container, Droplet, Mail, Megaphone, Search, ShoppingBag, type LucideIcon } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi } from '../modules/api';
import { useModules } from '../modules/state';
import { Toggle } from '../ui/form';
import { Page, errorText } from '../ui/page';
import { useProfile } from '../personal/profile';

const ICONS: Record<string, LucideIcon> = {
  store: ShoppingBag,
  research: Search,
  social: Megaphone,
  markets: CandlestickChart,
  health: Droplet,
  ops: Container,
  email: Mail,
};

export function ModulesPage() {
  const navigate = useNavigate();
  const modules = useModules((s) => s.modules);
  const setModules = useModules((s) => s.setModules);
  const refresh = useModules((s) => s.refresh);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [busy, setBusy] = useState('');
  const [permission, setPermission] = useState(typeof Notification === 'undefined' ? 'denied' : Notification.permission);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const toggle = async (id: string, enabled: boolean) => {
    setBusy(id);
    try {
      const r = await modulesApi.toggle(id, enabled);
      setModules(r.modules);
      void reloadPrompts();
      const m = r.modules.find((x) => x.id === id);
      if (enabled && id === 'store' && !m?.connected) navigate('/store');
      if (enabled && id === 'markets') navigate('/markets');
      if (enabled && id === 'ops') navigate('/ops');
      if (enabled && id === 'email') navigate('/email');
      if (enabled && id === 'whatsapp') navigate('/whatsapp');
      if (enabled && id === 'content') navigate('/content');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy('');
    }
  };

  const askNotifications = async () => {
    if (typeof Notification === 'undefined') return;
    setPermission(await Notification.requestPermission());
  };

  return (
    <Page
      label="Settings"
      title="Modules"
      intro="Extra skills for your own Alfred. Each one is off until you switch it on, and everything it saves stays on this computer. Installs for family members leave them all off."
    >
      <div className="mt-6 grid gap-3">
        {modules.length === 0 && (
          <p className="py-6 text-[15px]" style={{ color: 'var(--color-text-tertiary)' }}>Loading…</p>
        )}
        {modules.map((m) => {
          const Icon = ICONS[m.id] ?? Blocks;
          return (
            <div key={m.id} className="jos-panel flex items-center gap-4 p-5" data-module={m.id}>
              <div
                className="grid place-items-center w-11 h-11 rounded-xl shrink-0"
                style={{ background: m.enabled ? 'rgba(128,220,232,0.12)' : 'rgba(128,220,232,0.05)', color: m.enabled ? 'var(--color-accent)' : 'var(--color-text-tertiary)' }}
              >
                <Icon size={20} strokeWidth={1.75} />
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[16px] font-medium" style={{ color: 'var(--color-text)' }}>{m.name}</span>
                  {!m.available && (
                    <span className="jos-mono text-[11px] px-2 py-0.5 rounded-full" style={{ color: 'var(--color-text-tertiary)', border: '1px solid var(--color-border)' }}>
                      Coming soon
                    </span>
                  )}
                  {m.id === 'store' && m.enabled && (
                    <span className="text-[12px] flex items-center gap-1.5" style={{ color: m.connected ? 'var(--color-success)' : 'var(--color-warning)' }}>
                      <span className="jos-dot" style={{ background: 'currentColor' }} />
                      {m.connected ? 'Connected' : 'Not connected yet'}
                    </span>
                  )}
                </div>
                <p className="text-[14px] mt-0.5" style={{ color: 'var(--color-text-secondary)' }}>{m.summary}</p>
                {m.id === 'store' && m.enabled && (
                  <button type="button" className="mt-2 text-[14px] cursor-pointer" style={{ color: 'var(--color-accent)' }} onClick={() => navigate('/store')}>
                    {m.connected ? 'Open the Store →' : 'Connect your shop →'}
                  </button>
                )}
                {m.id === 'markets' && m.enabled && (
                  <button type="button" className="mt-2 text-[14px] cursor-pointer" style={{ color: 'var(--color-accent)' }} onClick={() => navigate('/markets')}>
                    Open Markets →
                  </button>
                )}
              </div>
              <Toggle label={`${m.name} module`} checked={m.enabled} disabled={!m.available || busy === m.id} onChange={(v) => void toggle(m.id, v)} />
            </div>
          );
        })}
      </div>

      <div className="jos-panel mt-6 p-5 flex items-center gap-4">
        {permission === 'granted' ? <BellRing size={20} style={{ color: 'var(--color-success)' }} /> : <Bell size={20} style={{ color: 'var(--color-text-tertiary)' }} />}
        <div className="flex-1">
          <div className="text-[15px]" style={{ color: 'var(--color-text)' }}>Pop-up alerts</div>
          <p className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
            {permission === 'granted'
              ? 'On. Late orders, returns, low stock and things waiting for approval pop up on your screen, even when Alfred is in the background.'
              : permission === 'denied'
                ? 'Blocked by the browser. Allow notifications for this page in the address bar to turn them on. Alerts still show inside Alfred.'
                : 'Let Alfred pop up on your screen when an order is late, stock runs low or something needs your approval.'}
          </p>
        </div>
        {permission === 'default' && (
          <button type="button" className="jos-btn jos-btn-primary" onClick={() => void askNotifications()}>Allow pop-ups</button>
        )}
      </div>
    </Page>
  );
}
