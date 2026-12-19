// jarvis-os: WhatsApp (ADR 0019). Chats come from WhatsApp's own "Export chat";
// ALFRED reads them here and never connects to WhatsApp or sends a message.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Bot, Copy, FileUp, MessageCircle, Search, Sparkles, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi } from '../modules/api';
import { useModules } from '../modules/state';
import { useProfile } from '../personal/profile';
import { Segmented } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';
import {
  CHAT_KINDS,
  KIND_COLOR,
  amountText,
  dueWhen,
  fileBase64,
  moneyText,
  stamp,
  waApi,
  type Chat,
  type ChatKind,
  type Draft,
  type Item,
  type Items,
  type Message,
  type Person,
  type QuoteGroup,
  type WaStatus,
} from '../whatsapp/api';

const INTRO =
  "Chats you export from WhatsApp, read here: quotes, decisions, promises, dates and questions waiting. ALFRED never connects to WhatsApp and never sends a message.";

type Tab = 'chats' | 'todo' | 'people' | 'quotes' | 'settings';

const today = () => new Date().toLocaleDateString('en-CA');

function Chip({ item }: { item: Item }) {
  return (
    <span className="text-[11px] uppercase tracking-wide px-2 py-0.5 rounded-md shrink-0" style={{ color: KIND_COLOR[item.kind], border: `1px solid ${KIND_COLOR[item.kind]}`, opacity: 0.9 }}>
      {item.label}
    </span>
  );
}

function ItemRow({ item, onShow, showChat }: { item: Item; onShow?: (n: number) => void; showChat?: boolean }) {
  const head =
    item.kind === 'quote'
      ? [item.unit_price && moneyText(item.unit_price), item.moq && `MOQ ${item.moq.toLocaleString()}`, item.lead_time, item.shipping && `shipping ${moneyText(item.shipping)}`].filter(Boolean).join(' · ')
      : item.kind === 'deadline'
        ? `“${item.said}” → ${item.due}`
        : item.text;
  return (
    <li className="py-3" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
      <div className="flex flex-wrap items-center gap-2">
        <Chip item={item} />
        {item.due && (
          <span className="text-[12px] jos-mono" style={{ color: item.due < today() ? 'var(--color-warning)' : 'var(--color-text-secondary)' }}>
            {item.kind === 'deadline' ? '' : `due ${item.due} · `}{dueWhen(item.due, today())}
          </span>
        )}
        {item.waiting_on && <span className="text-[12px]" style={{ color: item.waiting_on === 'you' ? 'var(--color-warning)' : 'var(--color-text-tertiary)' }}>waiting on {item.waiting_on}</span>}
        <span className="ml-auto text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
          {showChat && item.chat ? `${item.chat} · ` : ''}{item.who} · {stamp(item.ts)} · {item.source === 'ai' ? 'AI, checked' : 'rule'}
        </span>
      </div>
      {head && <div className="mt-1.5 text-[14px]" style={{ color: 'var(--color-text)' }}>{head}</div>}
      <div className="mt-1 flex items-start gap-2">
        <blockquote className="flex-1 text-[13px] pl-3 italic" style={{ borderLeft: '2px solid var(--color-border)', color: 'var(--color-text-secondary)' }}>
          {item.quote}
        </blockquote>
        {onShow && (
          <button type="button" className="text-[12px] shrink-0 underline-offset-2 hover:underline" style={{ color: 'var(--color-accent)' }} onClick={() => onShow(item.n[0])}>
            Show in chat
          </button>
        )}
      </div>
    </li>
  );
}

function ImportPanel({ onDone, compact }: { onDone: (c: Chat, needsMe: boolean) => void; compact?: boolean }) {
  const ref = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState<ChatKind>('supplier');
  const [busy, setBusy] = useState(false);

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    try {
      const r = await waApi.import(file.name, await fileBase64(file), kind);
      toast.success(r.new ? `${r.new.toLocaleString()} new message${r.new === 1 ? '' : 's'} from ${r.chat.title}.` : `Nothing new in ${r.chat.title}.`);
      if (r.skipped) toast.message(`${r.skipped} line${r.skipped === 1 ? '' : 's'} had dates that couldn't be read.`);
      onDone(r.chat, r.needs_me);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
      if (ref.current) ref.current.value = '';
    }
  };

  return (
    <Panel title={<span className="inline-flex items-center gap-2"><FileUp size={17} style={{ color: 'var(--color-accent)' }} /> Import a chat</span>}>
      <div className="flex flex-wrap items-center gap-3">
        {compact ? (
          <select className="jos-input h-10" value={kind} onChange={(e) => setKind(e.target.value as ChatKind)} aria-label="Kind of chat" disabled={busy}>
            {CHAT_KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
          </select>
        ) : <Segmented value={kind} options={CHAT_KINDS} onChange={setKind} disabled={busy} />}
        <input ref={ref} type="file" accept=".txt,.zip,text/plain,application/zip" className="hidden" onChange={(e) => void pick(e.target.files?.[0])} />
        <button type="button" className="jos-btn jos-btn-primary" disabled={busy} onClick={() => ref.current?.click()}>
          {busy ? 'Reading…' : compact ? 'Choose export' : 'Choose export (.txt or .zip)'}
        </button>
      </div>
      {!compact && (
        <ol className="mt-4 grid gap-1.5 text-[14px] list-decimal pl-5" style={{ color: 'var(--color-text-secondary)' }}>
          <li>In WhatsApp, open the chat. iPhone: tap the name at the top. Android: ⋮ then More.</li>
          <li>Choose <b>Export chat</b>. “Without media” is smaller and enough.</li>
          <li>Save the file to this PC (AirDrop, email it to yourself, or Google Drive) and choose it here.</li>
          <li>Export again later: only new messages are added.</li>
        </ol>
      )}
      <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>Stored encrypted on this PC, in this workspace only. Photos and voice notes aren't read.</p>
    </Panel>
  );
}

function ChatView({ chat, status, onChanged, onDeleted }: { chat: Chat; status: WaStatus; onChanged: (c: Chat) => void; onDeleted: () => void }) {
  const [items, setItems] = useState<Items | null>(null);
  const [msgs, setMsgs] = useState<{ messages: Message[]; total: number } | null>(null);
  const [q, setQ] = useState('');
  const [focus, setFocus] = useState(0);
  const [reading, setReading] = useState(false);
  const [note, setNote] = useState('');
  const [draft, setDraft] = useState<Draft | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [filter, setFilter] = useState<'all' | 'open'>('all');
  const msgRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      setItems(await waApi.items(chat.id));
      setMsgs(await waApi.messages(chat.id));
    } catch (e) {
      toast.error(errorText(e));
    }
  }, [chat.id]);

  useEffect(() => {
    setItems(null);
    setMsgs(null);
    setDraft(null);
    setFocus(0);
    void load();
  }, [load]);

  useEffect(() => {
    if (!focus || !msgRef.current) return;
    msgRef.current.querySelector(`[data-n="${focus}"]`)?.scrollIntoView({ block: 'center' });
  }, [focus, msgs]);

  const show = async (n: number) => {
    setQ('');
    setMsgs(await waApi.messages(chat.id, '', n));
    setFocus(n);
  };

  const search = async () => {
    setFocus(0);
    setMsgs(await waApi.messages(chat.id, q));
  };

  const read = async () => {
    setReading(true);
    try {
      const r = await waApi.read(chat.id);
      setItems(r);
      onChanged(r.chat);
      toast.success(r.dropped ? `Read. ${r.dropped} AI note${r.dropped === 1 ? '' : 's'} left out: the words weren't in the chat.` : 'Read.');
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setReading(false);
    }
  };

  const update = async (patch: Parameters<typeof waApi.update>[1]) => {
    try {
      onChanged(await waApi.update(chat.id, patch));
      if (patch.me) void load();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const makeDraft = async () => {
    setDrafting(true);
    try {
      setDraft(await waApi.draft(chat.id, note));
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setDrafting(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(`Delete ${chat.title} from ALFRED? Your WhatsApp isn't touched.`)) return;
    await waApi.remove(chat.id);
    onDeleted();
  };

  const list = (items?.items ?? []).filter((i) => filter === 'all' || (i.kind !== 'quote' && i.kind !== 'decision' && (!i.due || i.due >= today() || i.kind === 'commitment')));
  const others = chat.participants.filter((p) => p !== chat.me);

  return (
    <div className="grid gap-5 min-w-0">
      <Panel>
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1">
            <div className="text-[20px] font-semibold truncate" style={{ color: 'var(--color-text)' }}>{chat.title}</div>
            <div className="text-[13px] mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
              {chat.count.toLocaleString()} messages · {stamp(chat.first)} to {stamp(chat.last)} · imported {stamp(chat.imported[0]?.at)} · as new as that import
            </div>
          </div>
          <button type="button" className="jos-btn" aria-label="Delete chat" title="Delete chat" onClick={() => void remove()}><Trash2 size={16} /></button>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Segmented value={chat.kind} options={CHAT_KINDS} onChange={(kind) => void update({ kind })} />
          <label className="flex items-center gap-2 text-[13px] whitespace-nowrap" style={{ color: 'var(--color-text-secondary)' }}>
            You are
            <select className="jos-input h-9" value={chat.me ?? ''} onChange={(e) => void update({ me: e.target.value })}>
              {!chat.me && <option value="">Pick…</option>}
              {chat.participants.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          </label>
          {chat.kind === 'supplier' && (
            <input
              className="jos-input h-9 min-w-[200px]"
              defaultValue={chat.product}
              placeholder="Product (to compare quotes)"
              onBlur={(e) => e.target.value !== chat.product && void update({ product: e.target.value })}
            />
          )}
        </div>
        {!chat.me && (
          <p className="mt-3 text-[13px] flex items-center gap-2" style={{ color: 'var(--color-warning)' }}>
            <AlertTriangle size={14} /> Say which name is you, so ALFRED knows whose questions are waiting.
          </p>
        )}
        {chat.dates_guessed && (
          <p className="mt-2 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
            The dates could be day/month or month/day; read as {status.date_order === 'mdy' ? 'month/day' : 'day/month'} (Settings).
          </p>
        )}
      </Panel>

      <div className="grid gap-5 xl:grid-cols-[1.15fr_1fr] items-start">
        <Panel
          title="What's in it"
          aside={
            <div className="flex items-center gap-2">
              <Segmented value={filter} options={[{ id: 'all', label: 'All' }, { id: 'open', label: 'To act on' }]} onChange={setFilter} />
              <button type="button" className="jos-btn" disabled={reading || !items?.can_read} title={items?.can_read ? '' : 'No AI model is running'} onClick={() => void read()}>
                <Sparkles size={15} /> {reading ? 'Reading…' : chat.unread ? `Read ${Math.min(chat.unread, 600).toLocaleString()} new with AI` : 'Read with AI'}
              </button>
            </div>
          }
        >
          <p className="text-[13px] mb-2" style={{ color: 'var(--color-text-tertiary)' }}>
            Quotes, dates and waiting questions come from fixed rules. Decisions, promises and disagreements come from the AI model, and each one is kept only if its words are really in the message it names.
            {chat.read_at && ` AI last read ${stamp(chat.read_at)}.`}
            {items && items.dropped > 0 && ` ${items.dropped} AI note${items.dropped === 1 ? ' was' : 's were'} left out.`}
          </p>
          {!items ? <Empty>Loading…</Empty> : list.length === 0 ? <Empty>Nothing found yet.</Empty> : (
            <ul>{list.map((i, k) => <ItemRow key={`${i.kind}-${i.n[0]}-${k}`} item={i} onShow={(n) => void show(n)} />)}</ul>
          )}
        </Panel>

        <div className="grid gap-5 min-w-0">
          <Panel
            title="Messages"
            aside={
              <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); void search(); }}>
                <input className="jos-input h-9 w-44" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" />
                <button type="submit" className="jos-btn" aria-label="Search"><Search size={15} /></button>
              </form>
            }
          >
            <div ref={msgRef} className="max-h-[420px] overflow-y-auto pr-1 grid gap-1.5">
              {!msgs ? <Empty>Loading…</Empty> : msgs.messages.length === 0 ? <Empty>No messages match.</Empty> : msgs.messages.map((m) => {
                const mine = m.sender && m.sender === chat.me;
                return m.system ? (
                  <div key={m.n} data-n={m.n} className="text-center text-[12px] py-1" style={{ color: 'var(--color-text-tertiary)' }}>{m.text}</div>
                ) : (
                  <div key={m.n} data-n={m.n} className={`max-w-[88%] rounded-xl px-3 py-2 text-[14px] ${mine ? 'justify-self-end' : 'justify-self-start'}`}
                    style={{ background: mine ? 'rgba(118,188,164,0.12)' : 'rgba(128,220,232,0.06)', outline: focus === m.n ? '1px solid var(--color-accent)' : 'none' }}>
                    <div className="text-[11px] mb-0.5" style={{ color: 'var(--color-text-tertiary)' }}>#{m.n} · {m.sender} · {stamp(m.ts)}{m.edited ? ' · edited' : ''}</div>
                    <div className="whitespace-pre-wrap break-words" style={{ color: m.text ? 'var(--color-text)' : 'var(--color-text-tertiary)' }}>
                      {m.text || (m.deleted ? 'Deleted message' : `[${m.media}]`)}
                    </div>
                  </div>
                );
              })}
            </div>
            {msgs && msgs.total > msgs.messages.length && <p className="mt-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>Showing {msgs.messages.length} of {msgs.total.toLocaleString()}.</p>}
          </Panel>

          <Panel title={<span className="inline-flex items-center gap-2"><Bot size={17} style={{ color: 'var(--color-accent)' }} /> Draft a reply</span>}>
            <textarea className="jos-input w-full min-h-[70px] py-2" maxLength={600} value={note} onChange={(e) => setNote(e.target.value)}
              placeholder={others.length ? `What to tell ${others[0]} (prices, dates, yes or no)…` : 'What the reply should say…'} />
            <button type="button" className="jos-btn jos-btn-primary mt-2" disabled={drafting || !items?.can_read} onClick={() => void makeDraft()}>
              {drafting ? 'Writing…' : 'Draft'}
            </button>
            {draft && (
              <div className="mt-3">
                <div className="rounded-xl p-3 text-[14px] whitespace-pre-wrap" style={{ background: 'rgba(118,188,164,0.1)', color: 'var(--color-text)' }}>{draft.text}</div>
                {draft.problems.map((p) => (
                  <p key={p} className="mt-1.5 text-[13px] flex items-center gap-2" style={{ color: 'var(--color-warning)' }}><AlertTriangle size={14} /> {p}</p>
                ))}
                <div className="mt-2 flex items-center gap-3">
                  <button type="button" className="jos-btn" onClick={() => void navigator.clipboard.writeText(draft.text).then(() => toast.success('Copied. Paste it into WhatsApp.'))}>
                    <Copy size={15} /> Copy
                  </button>
                  <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{draft.note}</span>
                </div>
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}

function QuotesView() {
  const [data, setData] = useState<{ groups: QuoteGroup[]; store_connected: boolean } | null>(null);
  useEffect(() => {
    waApi.quotes().then(setData).catch((e) => toast.error(errorText(e)));
  }, []);
  if (!data) return <Empty>Loading…</Empty>;
  if (!data.groups.length) {
    return <Panel className="mt-5"><Empty>No supplier quotes yet. Import a supplier chat (and connect Email, if you use it): prices with a minimum order are picked up.</Empty></Panel>;
  }
  return (
    <div className="mt-5 grid gap-5">
      <p className="text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
        Landed cost = unit price plus shipping per unit (shipping for the whole order is spread over the minimum order). Cash needed = landed cost × minimum order. Only quotes with a minimum order compete for lowest. Taxes and duties aren't included.
      </p>
      {data.groups.map((g) => {
        const best = g.quotes.find((q) => q.best);
        return (
          <Panel key={g.product} title={g.product}>
            <div className="overflow-x-auto">
              <table className="w-full text-[14px]">
                <thead>
                  <tr className="text-left jos-label">
                    {['From', 'Supplier', 'Date', 'Unit price', 'Min. order', 'Lead time', 'Shipping', 'Landed / unit', 'Cash needed'].map((h) => <th key={h} className="py-2 pr-4 font-normal">{h}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {g.quotes.map((q) => (
                    <tr key={q.id} style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                      <td className="py-2 pr-4" style={{ color: 'var(--color-text-secondary)' }}>{q.channel}</td>
                      <td className="py-2 pr-4 max-w-[180px] truncate" style={{ color: 'var(--color-text)' }}>{q.supplier}</td>
                      <td className="py-2 pr-4 jos-mono whitespace-nowrap" style={{ color: 'var(--color-text-tertiary)' }}>{stamp(q.ts)}</td>
                      <td className="py-2 pr-4 jos-mono">{moneyText(q.unit_price)}</td>
                      <td className="py-2 pr-4 jos-mono">{q.moq?.toLocaleString() ?? '—'}{q.carried?.includes('moq') && '*'}</td>
                      <td className="py-2 pr-4">{q.lead_time || '—'}{q.carried?.includes('lead_time') && '*'}</td>
                      <td className="py-2 pr-4 jos-mono">{moneyText(q.shipping)}{q.carried?.includes('shipping') && '*'}</td>
                      <td className="py-2 pr-4 jos-mono whitespace-nowrap" style={{ color: q.best ? 'var(--color-success)' : 'var(--color-text)' }}>
                        {amountText(q.landed, q.currency)}{q.best && ' · lowest'}
                      </td>
                      <td className="py-2 pr-4 jos-mono">{amountText(q.cash_for_moq, q.currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {g.quotes.some((q) => q.carried?.length) && (
              <p className="mt-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>* Not in that message: taken from the same supplier's earlier quote in the chat.</p>
            )}
            {g.store ? (
              <p className="mt-3 text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
                In your store as <b style={{ color: 'var(--color-text)' }}>{g.store.name}</b>: sells at {amountText(g.store.price)}, cost now {amountText(g.store.cost_now)}, {g.store.sold_30d.toLocaleString()} sold in 30 days
                {best?.landed != null && ` · at the lowest landed cost, ${amountText(g.store.price - best.landed)} a unit before fees and ads`}.
              </p>
            ) : (
              <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
                {data.store_connected ? 'No store product matches this name. Set the product on the supplier chat to match.' : 'Connect a store to compare with your price and sales.'}
              </p>
            )}
          </Panel>
        );
      })}
    </div>
  );
}

function PeopleView() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [who, setWho] = useState('');
  const [items, setItems] = useState<Item[] | null>(null);
  useEffect(() => {
    waApi.people().then((r) => setPeople(r.people)).catch((e) => toast.error(errorText(e)));
  }, []);
  const pick = async (name: string) => {
    setWho(name);
    setItems(null);
    setItems((await waApi.timeline(name)).items);
  };
  return (
    <div className="mt-5 grid gap-5 lg:grid-cols-[260px_1fr] items-start">
      <Panel title="People">
        {!people ? <Empty>Loading…</Empty> : people.length === 0 ? <Empty>No one yet.</Empty> : (
          <ul className="grid gap-1">
            {people.map((p) => (
              <li key={p.name}>
                <button type="button" className="jos-nav-item w-full" data-active={who === p.name} onClick={() => void pick(p.name)}>
                  <span className="truncate flex-1 text-left">{p.name}</span>
                  <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{stamp(p.last.slice(0, 10))}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel title={who ? `Timeline: ${who}` : 'Timeline'}>
        {!who ? <Empty>Pick someone to see everything noted with them, oldest first.</Empty> : !items ? <Empty>Loading…</Empty> : items.length === 0 ? <Empty>Nothing noted yet. Try Read with AI on their chats.</Empty> : (
          <ul>{items.map((i, k) => <ItemRow key={k} item={i} showChat />)}</ul>
        )}
      </Panel>
    </div>
  );
}

function TodoView() {
  const [items, setItems] = useState<Item[] | null>(null);
  useEffect(() => {
    waApi.open().then((r) => setItems(r.items)).catch((e) => toast.error(errorText(e)));
  }, []);
  if (!items) return <Empty>Loading…</Empty>;
  const groups: [string, Item[]][] = [
    ['Waiting for your answer', items.filter((i) => i.kind === 'question' && i.waiting_on === 'you')],
    ['Dates and promises', items.filter((i) => i.kind === 'deadline' || i.kind === 'commitment')],
    ['Not settled', items.filter((i) => i.kind === 'disagreement' || (i.kind === 'question' && i.waiting_on !== 'you'))],
  ];
  return (
    <div className="mt-5 grid gap-5 lg:grid-cols-3 items-start">
      {groups.map(([title, list]) => (
        <Panel key={title} title={title} aside={<span className="jos-mono text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{list.length}</span>}>
          {list.length === 0 ? <Empty>Nothing.</Empty> : <ul>{list.map((i, k) => <ItemRow key={k} item={i} showChat />)}</ul>}
        </Panel>
      ))}
    </div>
  );
}

function SettingsView({ status, onStatus }: { status: WaStatus; onStatus: (s: WaStatus) => void }) {
  const [names, setNames] = useState(status.my_names.join(', '));
  const save = async (patch: Parameters<typeof waApi.settings>[0]) => {
    try {
      onStatus(await waApi.settings(patch));
      toast.success('Saved.');
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  const erase = async () => {
    if (window.prompt('Type ERASE to delete every imported chat in this workspace.') !== 'ERASE') return;
    onStatus(await waApi.erase());
    toast.success('Erased.');
  };
  return (
    <div className="mt-5 grid gap-5 lg:grid-cols-2 items-start">
      <Panel title="Your names in WhatsApp">
        <p className="text-[13px] mb-2" style={{ color: 'var(--color-text-tertiary)' }}>As they appear in exports, so ALFRED knows which messages are yours. Comma-separated.</p>
        <div className="flex gap-2">
          <input className="jos-input h-10 flex-1" value={names} onChange={(e) => setNames(e.target.value)} placeholder="Alex, Alex (work)" />
          <button type="button" className="jos-btn" onClick={() => void save({ my_names: names.split(',').map((s) => s.trim()).filter(Boolean) })}>Save</button>
        </div>
      </Panel>
      <Panel title="Dates in your exports">
        <p className="text-[13px] mb-3" style={{ color: 'var(--color-text-tertiary)' }}>Used only when an export's dates could be read either way (like 03/04).</p>
        <Segmented value={status.date_order} options={[{ id: 'dmy', label: 'Day first' }, { id: 'mdy', label: 'Month first' }, { id: 'ymd', label: 'Year first' }]} onChange={(date_order) => void save({ date_order })} />
      </Panel>
      <Panel title="Erase">
        <p className="text-[13px] mb-3" style={{ color: 'var(--color-text-tertiary)' }}>Deletes every imported chat, AI note and draft in this workspace from this PC. Your WhatsApp isn't touched.</p>
        <button type="button" className="jos-btn" onClick={() => void erase()}><Trash2 size={15} /> Erase WhatsApp data</button>
      </Panel>
    </div>
  );
}

export function WhatsAppPage() {
  const refreshModules = useModules((s) => s.refresh);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [status, setStatus] = useState<WaStatus | null>(null);
  const [chats, setChats] = useState<Chat[] | null>(null);
  const [sel, setSel] = useState('');
  const [tab, setTab] = useState<Tab>('chats');
  const [error, setError] = useState('');

  const loadChats = useCallback(async () => {
    const r = await waApi.chats();
    setChats(r.chats);
    setSel((s) => s || r.chats[0]?.id || '');
  }, []);

  useEffect(() => {
    waApi.status().then(setStatus).catch((e) => setError(errorText(e)));
  }, []);
  useEffect(() => {
    if (status?.enabled) loadChats().catch((e) => setError(errorText(e)));
  }, [status?.enabled, status?.chats, loadChats]);

  const current = useMemo(() => chats?.find((c) => c.id === sel) ?? null, [chats, sel]);

  if (!status) {
    return <Page label="Inbox" title="WhatsApp">{error ? <p className="mt-6" style={{ color: 'var(--color-error)' }}>{error}</p> : <Empty>Loading…</Empty>}</Page>;
  }

  if (!status.enabled) {
    return (
      <Page label="Inbox" title="WhatsApp" intro={INTRO}>
        <Panel className="mt-6">
          <p className="text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>The WhatsApp module is off in this workspace.</p>
          <button type="button" className="jos-btn jos-btn-primary mt-4" onClick={async () => {
            try {
              await modulesApi.toggle('whatsapp', true);
              setStatus(await waApi.status());
              void refreshModules();
              void reloadPrompts();
            } catch (e) {
              toast.error(errorText(e));
            }
          }}>Switch it on</button>
        </Panel>
      </Page>
    );
  }

  const imported = (c: Chat, needsMe: boolean) => {
    setSel(c.id);
    setTab('chats');
    void loadChats();
    if (needsMe) toast.message('Pick which name is you in this chat.');
  };

  return (
    <Page wide label="Inbox" title="WhatsApp" intro={INTRO}>
      {!chats ? <Empty>Loading…</Empty> : chats.length === 0 ? (
        <div className="mt-6 grid gap-5 lg:grid-cols-[1.2fr_1fr] items-start">
          <ImportPanel onDone={imported} />
          <Panel title="What ALFRED does with it">
            <ul className="grid gap-1.5 text-[14px] list-disc pl-5" style={{ color: 'var(--color-text-secondary)' }}>
              <li>Finds supplier quotes and compares them with email quotes and your store.</li>
              <li>Lists dates, promises, decisions and questions still waiting, with the exact words.</li>
              <li>Builds a timeline per partner or supplier.</li>
              <li>Drafts replies that you copy and send yourself.</li>
            </ul>
            {!status.writer && <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>No AI model is running: rules still work, reading and drafting need a model.</p>}
          </Panel>
        </div>
      ) : (
        <>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            <Segmented
              value={tab}
              options={[{ id: 'chats', label: 'Chats' }, { id: 'todo', label: 'To do' }, { id: 'people', label: 'People' }, { id: 'quotes', label: 'Supplier quotes' }, { id: 'settings', label: 'Settings' }]}
              onChange={setTab}
            />
          </div>
          {tab === 'chats' && (
            <div className="mt-5 grid gap-5 lg:grid-cols-[280px_minmax(0,1fr)] items-start">
              <div className="grid gap-5 min-w-0">
                <Panel title="Chats">
                  <ul className="grid gap-1">
                    {chats.map((c) => (
                      <li key={c.id}>
                        <button type="button" className="jos-nav-item w-full" data-active={c.id === sel} onClick={() => setSel(c.id)}>
                          <MessageCircle size={15} className="shrink-0" />
                          <span className="min-w-0 flex-1 text-left">
                            <span className="block truncate">{c.title}</span>
                            <span className="block text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{CHAT_KINDS.find((k) => k.id === c.kind)?.label} · {stamp(c.last)}</span>
                          </span>
                          {c.unread > 0 && <span className="text-[11px] jos-mono px-1.5 rounded" style={{ background: 'rgba(128,220,232,0.12)', color: 'var(--color-accent)' }}>{c.unread > 999 ? '999+' : c.unread}</span>}
                        </button>
                      </li>
                    ))}
                  </ul>
                </Panel>
                <ImportPanel compact onDone={imported} />
              </div>
              {current ? (
                <ChatView
                  key={current.id}
                  chat={current}
                  status={status}
                  onChanged={(c) => setChats((all) => all?.map((x) => (x.id === c.id ? c : x)) ?? null)}
                  onDeleted={() => { setSel(''); void loadChats(); }}
                />
              ) : <Empty>Pick a chat.</Empty>}
            </div>
          )}
          {tab === 'todo' && <TodoView />}
          {tab === 'people' && <PeopleView />}
          {tab === 'quotes' && <QuotesView />}
          {tab === 'settings' && <SettingsView status={status} onStatus={(s) => { setStatus(s); void loadChats(); }} />}
        </>
      )}
    </Page>
  );
}
