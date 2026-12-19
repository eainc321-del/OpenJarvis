import { useCallback, useEffect, useState } from 'react';
import { Info, RefreshCw } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type Integration, type IntegrationStatus } from '../modules/api';
import { useModules } from '../modules/state';
import { Empty, Page, errorText } from '../ui/page';

export const STATUS_INFO: Record<IntegrationStatus, { label: string; color: string }> = {
  connected: { label: 'Connected', color: 'var(--color-success)' },
  configured: { label: 'Set up, not checked yet', color: 'var(--color-accent)' },
  limited: { label: 'Rate-limited', color: 'var(--color-warning)' },
  auth_required: { label: 'Key refused', color: 'var(--color-error)' },
  disconnected: { label: 'Not in use', color: 'var(--color-text-tertiary)' },
  error: { label: 'Error', color: 'var(--color-error)' },
  config_required: { label: 'Needs setup', color: 'var(--color-warning)' },
  planned: { label: 'Planned', color: 'var(--color-text-tertiary)' },
};

function ago(ts?: number | null): string {
  if (!ts) return '';
  const s = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function Card({ item, onCheck, checking }: { item: Integration; onCheck: () => void; checking: boolean }) {
  const st = STATUS_INFO[item.status];
  const disconnectedOff = item.status === 'disconnected' && !item.checked_at;
  const canCheck = !['planned', 'config_required'].includes(item.status) && !item.off && ['shopify', 'coingecko', 'finnhub', 'ntfy', 'cloud_worker'].includes(item.id);
  return (
    <div className="jos-panel p-5" data-integration={item.id} data-status={item.status} style={{ opacity: item.status === 'planned' ? 0.75 : 1 }}>
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[16px] font-medium" style={{ color: 'var(--color-text)' }}>{item.name}</span>
            <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{item.category}</span>
          </div>
          <div className="flex items-center gap-1.5 mt-1 text-[13px]" style={{ color: st.color }}>
            <span className="jos-dot" style={{ background: disconnectedOff ? 'transparent' : st.color, border: disconnectedOff ? '1px solid var(--color-border)' : undefined }} />
            {item.status === 'planned' ? `Planned · phase ${item.phase}` : st.label}
            {item.account && <span style={{ color: 'var(--color-text-tertiary)' }}>· {item.account}</span>}
          </div>
          {item.message && <p className="text-[13px] mt-1" style={{ color: 'var(--color-text-secondary)' }}>{item.message}</p>}
          {item.watched && !item.off && item.status !== 'config_required' && (
            <p className="text-[12px] mt-1" data-watched={item.watched} style={{ color: item.watched === '24/7' ? 'var(--color-success)' : 'var(--color-text-tertiary)' }}>
              {item.watched === '24/7' ? 'Checked 24/7 by your cloud worker' : 'Checked while ALFRED runs on this PC'}
            </p>
          )}
          {(item.checked_at || item.last_ok) && (
            <p className="text-[12px] mt-1" style={{ color: 'var(--color-text-tertiary)' }}>
              {item.checked_at ? `Last call ${ago(item.checked_at)}` : ''}
              {item.last_ok && item.last_ok !== item.checked_at ? ` · last worked ${ago(item.last_ok)}` : ''}
              {item.calls ? ` · ${item.calls} calls, ${item.failures ?? 0} failed since ALFRED started` : ''}
            </p>
          )}
        </div>
        {canCheck && (
          <button type="button" className="jos-btn" disabled={checking} onClick={onCheck} title="Make one read-only call now">
            <RefreshCw size={14} className={checking ? 'animate-spin' : ''} /> Check
          </button>
        )}
      </div>
      <dl className="mt-3 grid gap-1 text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>
        <div><dt className="inline jos-label mr-1.5">Reads</dt><dd className="inline">{item.reads}</dd></div>
        <div><dt className="inline jos-label mr-1.5">Changes</dt><dd className="inline">{item.writes}</dd></div>
        <div><dt className="inline jos-label mr-1.5">Sign-in</dt><dd className="inline">{item.auth}</dd></div>
        <div><dt className="inline jos-label mr-1.5">Cost</dt><dd className="inline">{item.cost}</dd></div>
        {item.notes && <div style={{ color: 'var(--color-text-tertiary)' }}>{item.notes}</div>}
      </dl>
    </div>
  );
}

export function IntegrationsPage() {
  const generation = useModules((s) => s.generation);
  const [items, setItems] = useState<Integration[] | null>(null);
  const [workspace, setWorkspace] = useState('');
  const [monitoring, setMonitoring] = useState('');
  const [checking, setChecking] = useState('');

  const load = useCallback(async () => {
    try {
      const r = await modulesApi.integrations();
      setItems(r.items);
      setWorkspace(r.workspace.name);
      setMonitoring(r.monitoring);
    } catch (e) {
      toast.error(errorText(e));
      setItems([]);
    }
  }, []);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(), 30000);
    return () => window.clearInterval(t);
  }, [load, generation]);

  const check = async (id: string) => {
    setChecking(id);
    try {
      const r = await modulesApi.checkIntegration(id);
      setItems((all) => (all ?? []).map((i) => (i.id === id ? r : i)));
      if (r.status === 'connected') toast.success(`${r.name} answered.`);
      else toast.error(`${r.name}: ${r.message || STATUS_INFO[r.status].label}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setChecking('');
    }
  };

  const all = items ?? [];
  const live = all.filter((i) => i.status !== 'planned' && !i.other_workspace);
  const elsewhere = all.filter((i) => i.other_workspace);
  const planned = all.filter((i) => i.status === 'planned');

  return (
    <Page
      label="Settings"
      title="Integrations"
      intro="The outside services ALFRED uses, what each one can read and change, and how it’s doing. A light turns green only after a real call worked. Keys are never shown here."
    >
      <div className="mt-5 flex items-start gap-2 text-[13px] px-4 py-3 rounded-xl" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}>
        <Info size={14} className="mt-0.5 shrink-0" />
        <span>{monitoring}{workspace ? ` Showing the ${workspace} workspace.` : ''}</span>
      </div>

      {items === null ? <Empty>Loading…</Empty> : (
        <>
          <h2 className="jos-label mt-7 mb-2">In use here</h2>
          <div className="grid gap-3 lg:grid-cols-2">
            {live.map((i) => <Card key={i.id} item={i} checking={checking === i.id} onCheck={() => void check(i.id)} />)}
          </div>
          {elsewhere.length > 0 && (
            <>
              <h2 className="jos-label mt-7 mb-2">Used in other workspaces</h2>
              <div className="grid gap-3 lg:grid-cols-2">
                {elsewhere.map((i) => <Card key={i.id} item={i} checking={false} onCheck={() => undefined} />)}
              </div>
            </>
          )}
          <h2 className="jos-label mt-7 mb-2">Planned (not built yet)</h2>
          <div className="grid gap-3 lg:grid-cols-2">
            {planned.map((i) => <Card key={i.id} item={i} checking={false} onCheck={() => undefined} />)}
          </div>
        </>
      )}
    </Page>
  );
}
