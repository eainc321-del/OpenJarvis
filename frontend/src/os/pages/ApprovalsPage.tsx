import { useCallback, useEffect, useState } from 'react';
import { Check, CheckCheck, Clock, ShoppingBag, X } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type Approval } from '../modules/api';
import { useModules } from '../modules/state';
import { Empty, Page, Panel, errorText } from '../ui/page';

const STATUS: Record<Approval['status'], { label: string; color: string }> = {
  pending: { label: 'Waiting', color: 'var(--color-accent)' },
  running: { label: 'Running', color: 'var(--color-accent)' },
  done: { label: 'Done', color: 'var(--color-success)' },
  failed: { label: 'Failed', color: 'var(--color-error)' },
  rejected: { label: 'Rejected', color: 'var(--color-text-tertiary)' },
  expired: { label: 'Expired', color: 'var(--color-text-tertiary)' },
};

function when(ts: number): string {
  const d = new Date(ts * 1000);
  const today = new Date();
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === today.toDateString() ? `Today ${time}` : `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })} ${time}`;
}

export function ApprovalsPage() {
  const setPending = useModules((s) => s.setPending);
  const [items, setItems] = useState<Approval[] | null>(null);
  const [busy, setBusy] = useState('');

  const load = useCallback(async () => {
    try {
      const r = await modulesApi.approvals();
      setItems(r.items);
      setPending(r.pending);
    } catch (e) {
      toast.error(errorText(e));
      setItems([]);
    }
  }, [setPending]);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(), 15000);
    return () => window.clearInterval(t);
  }, [load]);

  const decide = async (item: Approval, approve: boolean) => {
    setBusy(item.id);
    try {
      const r = approve ? await modulesApi.approve(item.id) : await modulesApi.reject(item.id);
      if (r.status === 'done') toast.success(r.result || 'Done');
      else if (r.status === 'failed') toast.error(`Didn’t work: ${r.result}`);
      else toast(`Rejected: ${item.title}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy('');
      void load();
    }
  };

  const pending = (items ?? []).filter((i) => i.status === 'pending' || i.status === 'running');
  const history = (items ?? []).filter((i) => i.status !== 'pending' && i.status !== 'running');

  return (
    <Page
      label="Business"
      title="Approvals"
      intro="Alfred never changes your shop on his own. Price changes, stock changes, discount codes and shipping updates he suggests wait here until you approve them, here or by saying “yes, approve it”. Unanswered ones lapse after a week."
    >
      <div className="mt-6 grid gap-3">
        {items === null ? <Empty>Loading…</Empty> : pending.length === 0 ? (
          <div className="jos-panel p-8 grid place-items-center text-center">
            <CheckCheck size={28} style={{ color: 'var(--color-success)' }} />
            <p className="mt-3 text-[15px]" style={{ color: 'var(--color-text)' }}>Nothing waiting for you.</p>
            <p className="mt-1 text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>Ask Alfred for a change, for example “put the posture corrector up to $29.99”.</p>
          </div>
        ) : pending.map((item) => (
          <div key={item.id} className="jos-panel p-5 flex flex-wrap items-center gap-4" data-approval={item.kind}>
            <div className="grid place-items-center w-10 h-10 rounded-xl shrink-0" style={{ background: 'rgba(128,220,232,0.1)', color: 'var(--color-accent)' }}>
              <ShoppingBag size={18} />
            </div>
            <div className="flex-1 min-w-[220px]">
              <div className="text-[16px] font-medium" style={{ color: 'var(--color-text)' }}>{item.title}</div>
              <div className="text-[14px] mt-0.5" style={{ color: item.details.includes('Warning') ? 'var(--color-warning)' : 'var(--color-text-secondary)' }}>{item.details}</div>
              <div className="flex items-center gap-1.5 mt-1 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
                <Clock size={12} /> {when(item.created_at)}
              </div>
            </div>
            <div className="flex gap-2">
              <button type="button" className="jos-btn" disabled={busy === item.id || item.status === 'running'} onClick={() => void decide(item, false)}>
                <X size={16} /> Reject
              </button>
              <button type="button" className="jos-btn jos-btn-primary" disabled={busy === item.id || item.status === 'running'} onClick={() => void decide(item, true)}>
                <Check size={16} /> {busy === item.id || item.status === 'running' ? 'Working…' : 'Approve'}
              </button>
            </div>
          </div>
        ))}
      </div>

      {history.length > 0 && (
        <Panel className="mt-6" title="History">
          <ul>
            {history.map((item) => (
              <li key={item.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <span className="w-20 shrink-0 text-[13px]" style={{ color: STATUS[item.status].color }}>{STATUS[item.status].label}</span>
                <span className="flex-1 min-w-[200px]" style={{ color: 'var(--color-text)' }}>
                  {item.title}
                  <span className="block text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{item.result || item.details}</span>
                </span>
                <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{when(item.decided_at ?? item.created_at)}</span>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </Page>
  );
}
