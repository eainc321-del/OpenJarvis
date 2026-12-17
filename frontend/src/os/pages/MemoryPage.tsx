import { useCallback, useEffect, useState } from 'react';
import { Brain, Pin, PinOff, Plus, Search, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { MEMORY_KINDS, dayTime, execApi, type Decision, type MemoryItem, type MemoryKind } from '../executive/api';
import { activeWorkspace, useModules } from '../modules/state';
import { Segmented } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

type Tab = 'memory' | 'decisions';

export function MemoryPage() {
  const ws = useModules(activeWorkspace);
  const [tab, setTab] = useState<Tab>('memory');
  const [items, setItems] = useState<MemoryItem[] | null>(null);
  const [decisions, setDecisions] = useState<Decision[] | null>(null);
  const [q, setQ] = useState('');
  const [kind, setKind] = useState<MemoryKind | ''>('');
  const [text, setText] = useState('');
  const [newKind, setNewKind] = useState<MemoryKind>('fact');
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');

  const load = useCallback(() => {
    execApi.memory(q, kind).then((r) => setItems(r.items)).catch((e) => { toast.error(errorText(e)); setItems([]); });
  }, [q, kind]);

  useEffect(() => {
    const t = window.setTimeout(load, 200);
    return () => window.clearTimeout(t);
  }, [load]);

  useEffect(() => {
    if (tab === 'decisions') execApi.decisions().then((r) => setDecisions(r.decisions)).catch(() => setDecisions([]));
  }, [tab]);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await execApi.remember(text.trim(), newKind);
      setText('');
      load();
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const change = async (m: MemoryItem, c: Parameters<typeof execApi.changeMemory>[1]) => {
    try {
      await execApi.changeMemory(m.id, c);
      load();
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const forget = async (m: MemoryItem) => {
    try {
      await execApi.forget(m.id);
      load();
      toast.success('Forgotten');
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  const forgetAll = async () => {
    if (!window.confirm(`Delete everything ALFRED remembers in ${ws?.name ?? 'this workspace'}? This can't be undone.`)) return;
    try {
      const r = await execApi.forgetAll();
      toast.success(`Deleted ${r.deleted}`);
      load();
    } catch (err) {
      toast.error(errorText(err));
    }
  };

  return (
    <Page
      label="Knowledge"
      title={<span className="flex items-center gap-2.5"><Brain size={24} style={{ color: 'var(--color-accent)' }} /> Memory</span>}
      intro={`What ALFRED remembers in ${ws?.name ?? 'this workspace'}. He saves something only when you ask ("remember that…"), never passwords, keys or card numbers. Each workspace has its own memory.`}
      actions={<Segmented<Tab> value={tab} onChange={setTab} options={[{ id: 'memory', label: 'Memory' }, { id: 'decisions', label: 'Decisions log' }]} />}
    >
      {tab === 'memory' ? (
        <div className="mt-6 grid gap-5">
          <Panel title="Remember something">
            <form onSubmit={add} className="flex flex-wrap gap-2">
              <input className="jos-input flex-1 min-w-[260px]" value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. Supplier Lin ships on Tuesdays" aria-label="Something to remember" maxLength={1000} />
              <select className="jos-input w-[140px]" value={newKind} onChange={(e) => setNewKind(e.target.value as MemoryKind)} aria-label="Kind">
                {MEMORY_KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
              </select>
              <button type="submit" className="jos-btn jos-btn-primary" disabled={!text.trim()}><Plus size={15} /> Save</button>
            </form>
          </Panel>
          <Panel
            title="Remembered"
            aside={items && items.length > 0 ? <button type="button" className="text-[13px] cursor-pointer hover:underline" style={{ color: 'var(--color-error)' }} onClick={() => void forgetAll()}>Delete all</button> : undefined}
          >
            <div className="flex flex-wrap gap-2 mb-3">
              <div className="relative flex-1 min-w-[220px]">
                <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--color-text-tertiary)' }} />
                <input className="jos-input w-full pl-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search memory" aria-label="Search memory" />
              </div>
              <select className="jos-input w-[160px]" value={kind} onChange={(e) => setKind(e.target.value as MemoryKind | '')} aria-label="Filter by kind">
                <option value="">All kinds</option>
                {MEMORY_KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
              </select>
            </div>
            {items === null ? <Empty>Loading…</Empty> : items.length === 0 ? (
              <Empty>{q || kind ? 'Nothing matches.' : 'Nothing remembered yet.'}</Empty>
            ) : (
              <ul className="grid gap-1">
                {items.map((m) => (
                  <li key={m.id} className="flex items-start gap-3 py-2.5" style={{ borderTop: '1px solid var(--color-border-subtle)' }} data-memory={m.id}>
                    <span className="mt-0.5 h-6 px-2 rounded-md text-[12px] inline-flex items-center capitalize shrink-0" style={{ border: '1px solid var(--color-border)', color: m.kind === 'decision' ? 'var(--color-success)' : 'var(--color-text-tertiary)' }}>{m.kind}</span>
                    <div className="flex-1 min-w-0">
                      {editing === m.id ? (
                        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setEditing(null); if (draft.trim() && draft !== m.text) void change(m, { text: draft.trim() }); }}>
                          <input className="jos-input flex-1" value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus aria-label="Edit memory" />
                          <button type="submit" className="jos-btn">Save</button>
                        </form>
                      ) : (
                        <button type="button" className="text-left text-[15px] cursor-text" style={{ color: 'var(--color-text)' }} onClick={() => { setEditing(m.id); setDraft(m.text); }} title="Click to edit">{m.text}</button>
                      )}
                      <div className="text-[12px] mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
                        {m.source === 'conversation' ? 'Said in conversation' : 'Added here'} · {dayTime(m.created_at)}{m.updated_at > m.created_at + 1 ? ` · edited ${dayTime(m.updated_at)}` : ''}
                      </div>
                    </div>
                    <button type="button" className="p-1.5 cursor-pointer" aria-label={m.pinned ? 'Unpin' : 'Pin'} title={m.pinned ? 'Unpin' : 'Pin to the top'} onClick={() => void change(m, { pinned: !m.pinned })}>
                      {m.pinned ? <PinOff size={15} style={{ color: 'var(--color-accent)' }} /> : <Pin size={15} style={{ color: 'var(--color-text-tertiary)' }} />}
                    </button>
                    <button type="button" className="p-1.5 cursor-pointer" aria-label={`Forget: ${m.text}`} onClick={() => void forget(m)}>
                      <Trash2 size={15} style={{ color: 'var(--color-text-tertiary)' }} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      ) : (
        <div className="mt-6">
          <Panel title="Decisions log">
            <p className="text-[14px] mb-3" style={{ color: 'var(--color-text-secondary)' }}>Decisions you asked ALFRED to remember, and every approval you answered in this workspace.</p>
            {decisions === null ? <Empty>Loading…</Empty> : decisions.length === 0 ? <Empty>No decisions yet.</Empty> : (
              <ul className="grid gap-1">
                {decisions.map((d) => (
                  <li key={`${d.at}${d.title}`} className="grid sm:grid-cols-[150px_110px_1fr] gap-1 sm:gap-4 py-2.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                    <span style={{ color: 'var(--color-text-tertiary)' }}>{dayTime(d.at)}</span>
                    <span className="capitalize" style={{ color: d.kind === 'rejected' ? 'var(--color-warning)' : 'var(--color-success)' }}>{d.kind}</span>
                    <span style={{ color: 'var(--color-text)' }}>{d.title}{d.detail && <span style={{ color: 'var(--color-text-tertiary)' }}> · {d.detail}</span>}</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      )}
    </Page>
  );
}
