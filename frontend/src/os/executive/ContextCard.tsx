// jarvis-os: the Command page's contextual card. Shows the department being
// discussed (store, markets, memory) or, by default, the top of today's plan.
import { useEffect, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router';
import { Brain, CandlestickChart, ListChecks, ShoppingBag } from 'lucide-react';
import { useAppStore } from '../../lib/store';
import { modulesApi, type Overview, type Quote } from '../modules/api';
import { contextFor, type Department } from './context';
import { execApi, type MemoryItem, type Plan } from './api';

function Line({ left, right, tone }: { left: ReactNode; right?: ReactNode; tone?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5 text-[14px]">
      <span className="min-w-0 truncate" style={{ color: 'var(--color-text-secondary)' }}>{left}</span>
      {right !== undefined && <span className="tabular-nums shrink-0" style={{ color: tone ?? 'var(--color-text)' }}>{right}</span>}
    </div>
  );
}

const TITLES: Record<Department, { title: string; icon: ReactNode; link: string }> = {
  executive: { title: 'Today', icon: <ListChecks size={15} />, link: '/executive' },
  store: { title: 'Store', icon: <ShoppingBag size={15} />, link: '/store' },
  markets: { title: 'Markets', icon: <CandlestickChart size={15} />, link: '/markets' },
  memory: { title: 'Memory', icon: <Brain size={15} />, link: '/memory' },
};

export function ContextCard() {
  const navigate = useNavigate();
  const messages = useAppStore((s) => s.messages);
  const asked = contextFor(messages);
  const [dept, setDept] = useState<Department>('executive');
  const [body, setBody] = useState<ReactNode>(null);

  useEffect(() => {
    let live = true;
    const show = (d: Department, node: ReactNode) => { if (live) { setDept(d); setBody(node); } };
    const today = () => execApi.plan().then((p: Plan) => show('executive', p.items.length === 0
      ? <p className="text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>Nothing needs you today from what I can see.</p>
      : <>{p.items.slice(0, 4).map((i) => <Line key={i.key} left={`${i.rank}. ${i.title}`} />)}{p.items.length > 4 && <Line left={`and ${p.items.length - 4} more`} />}</>,
    )).catch(() => show('executive', null));

    const want = asked ?? 'executive';
    if (want === 'store') {
      modulesApi.overview('today').then((o: Overview) => show('store', <>
        <Line left="Orders today" right={o.today.orders} />
        <Line left="Sales today" right={`${o.store.currency === 'USD' ? '$' : ''}${o.today.revenue.toFixed(2)}`} />
        <Line left="To ship" right={o.to_ship.length} tone={o.to_ship.some((t) => t.late) ? 'var(--color-warning)' : undefined} />
        <Line left="Low stock" right={o.low_stock.length} tone={o.low_stock.length ? 'var(--color-warning)' : undefined} />
      </>)).catch(today);
    } else if (want === 'markets') {
      modulesApi.watchlist().then((w) => {
        const rows = w.items.filter((q: Quote) => q.change_day !== null).sort((a, b) => Math.abs(b.change_day ?? 0) - Math.abs(a.change_day ?? 0)).slice(0, 4);
        if (!rows.length) return today();
        show('markets', <>{rows.map((q) => (
          <Line key={q.symbol} left={q.name} right={`${(q.change_day ?? 0) >= 0 ? '+' : ''}${(q.change_day ?? 0).toFixed(1)}%`} tone={(q.change_day ?? 0) >= 0 ? 'var(--color-success)' : 'var(--color-warning)'} />
        ))}<p className="mt-1 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Research only, not advice.</p></>);
      }).catch(today);
    } else if (want === 'memory') {
      execApi.memory().then((r) => show('memory', r.items.length === 0
        ? <p className="text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>Nothing remembered here yet.</p>
        : <>{r.items.slice(0, 4).map((m: MemoryItem) => <Line key={m.id} left={m.text} />)}</>,
      )).catch(today);
    } else {
      void today();
    }
    return () => { live = false; };
  }, [asked]);

  const t = TITLES[dept];
  return (
    <section className="jos-panel p-5 jos-enter" aria-label="In focus" data-context={dept}>
      <header className="flex items-center gap-2.5 mb-3.5">
        <span style={{ color: 'var(--color-accent)' }}>{t.icon}</span>
        <h2 className="jos-label" style={{ color: 'var(--color-text-secondary)' }}>{t.title}</h2>
        <button type="button" className="ml-auto text-[13px] cursor-pointer hover:underline" style={{ color: 'var(--color-accent)' }} onClick={() => navigate(t.link)}>Open</button>
      </header>
      {body ?? <p className="text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>Loading…</p>}
      {asked && asked !== 'executive' && dept === asked && (
        <p className="mt-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Shown because of what you were just discussing.</p>
      )}
    </section>
  );
}
