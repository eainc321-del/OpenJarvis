// jarvis-os: Content (ADR 0019). Brands, research videos with a score that
// shows its parts, original scripts, a rules check, named review for regulated
// brands, a library and calendar. ALFRED never posts.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CalendarDays, CheckCircle2, ChevronLeft, ChevronRight, Copy, ExternalLink, KeyRound, Plus, Search, ShieldCheck, Sparkles, Trash2, Wand2 } from 'lucide-react';
import { useNavigate } from 'react-router';
import { toast } from 'sonner';
import {
  DIVISIONS,
  PLATFORMS,
  STATUSES,
  compact,
  contentApi,
  duration,
  monthGrid,
  scriptText,
  shiftMonth,
  type Brand,
  type Check,
  type ContentItem,
  type ContentStatus,
  type OwnSummary,
  type Score,
  type Script,
  type Video,
} from '../content/api';
import { modulesApi } from '../modules/api';
import { useModules } from '../modules/state';
import { useProfile } from '../personal/profile';
import { Segmented } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

const INTRO =
  'Research what works, write original scripts, check them, and plan them. Every number shows where and when it was read. ALFRED never posts.';

type Tab = 'research' | 'library' | 'calendar' | 'results' | 'check' | 'settings';

const localToday = () => new Date().toLocaleDateString('en-CA');

function fail(e: unknown) {
  toast.error(errorText(e));
}

function ScoreView({ s }: { s: Score }) {
  return (
    <div className="grid gap-1.5">
      <div className="flex items-baseline gap-2">
        <span className="text-[26px] font-semibold jos-mono" style={{ color: 'var(--color-text)' }}>{s.score ?? '—'}</span>
        <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>opportunity score{s.missing.length ? `, ${s.missing.length} part${s.missing.length === 1 ? '' : 's'} not read` : ''}</span>
      </div>
      <ul className="grid gap-1" aria-label="How the score is made">
        {s.parts.map((p) => (
          <li key={p.id} className="grid grid-cols-[150px_1fr_34px] items-center gap-2 text-[12px]" title={p.shown}>
            <span className="truncate" style={{ color: 'var(--color-text-secondary)' }}>{p.label} <span style={{ color: 'var(--color-text-tertiary)' }}>{p.weight}%</span></span>
            <span className="h-1.5 rounded-full overflow-hidden" style={{ background: 'rgba(128,220,232,0.08)' }}>
              {p.value !== null && <span className="block h-full rounded-full" style={{ width: `${Math.max(2, p.value)}%`, background: 'var(--color-accent)' }} />}
            </span>
            <span className="jos-mono text-right" style={{ color: p.value === null ? 'var(--color-text-tertiary)' : 'var(--color-text)' }}>{p.value ?? '—'}</span>
          </li>
        ))}
      </ul>
      <p className="text-[11px]" style={{ color: 'var(--color-text-tertiary)' }}>{s.parts.filter((p) => p.value !== null).map((p) => `${p.label}: ${p.shown}`).join(' · ')}</p>
    </div>
  );
}

function Findings({ check }: { check: Check }) {
  if (check.ok) {
    return <p className="text-[13px] flex items-center gap-2" style={{ color: 'var(--color-success)' }}><CheckCircle2 size={15} /> No rule flagged anything. {check.note}</p>;
  }
  return (
    <div className="grid gap-1.5">
      {check.findings.map((f) => (
        <div key={f.rule} className="text-[13px] flex items-start gap-2" style={{ color: f.severity === 'block' ? 'var(--color-error)' : 'var(--color-warning)' }}>
          <AlertTriangle size={14} className="shrink-0 mt-0.5" />
          <span>
            <b>{f.severity === 'block' ? 'Blocks it' : 'Check'}:</b> {f.why}
            {f.found.length > 0 && <span style={{ color: 'var(--color-text-secondary)' }}> ({f.found.map((x) => `“${x}”`).join(', ')})</span>}
          </span>
        </div>
      ))}
      {check.ai && (
        <div className="mt-1 text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>
          {check.ai.note} {check.ai.issues.length === 0 ? 'Nothing more found.' : check.ai.issues.map((i) => `“${i.quote}”: ${i.why}`).join(' · ')}
        </div>
      )}
      <p className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{check.note}</p>
    </div>
  );
}

function VideoCard({ v, onChange, onScript }: { v: Video; onChange: () => void; onScript: (v: Video) => void }) {
  const [busy, setBusy] = useState(false);
  const analyse = async () => {
    setBusy(true);
    try {
      await contentApi.analyse(v.id);
      onChange();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const a = v.analysis;
  return (
    <article className="jos-panel p-4 grid gap-4 md:grid-cols-[1fr_280px]">
      <div className="min-w-0">
        <div className="flex items-start gap-2">
          <h3 className="text-[15px] font-semibold flex-1 min-w-0" style={{ color: 'var(--color-text)' }}>{v.title || v.url}</h3>
          {v.url && <a href={v.url} target="_blank" rel="noreferrer noopener" aria-label="Open the video" style={{ color: 'var(--color-accent)' }}><ExternalLink size={15} /></a>}
        </div>
        <div className="mt-1 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
          {[v.platform, v.creator, v.posted && `posted ${v.posted}`, duration(v.length_s)].filter(Boolean).join(' · ')}
        </div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[13px] jos-mono" style={{ color: 'var(--color-text-secondary)' }}>
          <span>{compact(v.views)} views</span>
          <span>{compact(v.followers)} followers</span>
          <span>{compact(v.likes)} likes</span>
          <span>{compact(v.comments)} comments</span>
          {v.shares !== null && <span>{compact(v.shares)} shares</span>}
        </div>
        <div className="mt-1 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
          {v.read_at ? `Numbers as read on ${v.read_at}, ${v.read_from}.` : 'No numbers yet.'}
        </div>
        {a ? (
          <dl className="mt-3 grid gap-1 text-[13px]">
            {([['Hook', a.hook], ['Structure', a.structure], ['Audience', a.audience], ['Editing', a.editing], ['Length', a.length], ['Call to action', a.cta], ['Why it works', a.why_it_works], ['To try', a.to_try]] as const).map(([k, t]) => (
              <div key={k} className="grid grid-cols-[110px_1fr] gap-2">
                <dt style={{ color: 'var(--color-text-tertiary)' }}>{k}</dt>
                <dd style={{ color: 'var(--color-text-secondary)' }}>{t}</dd>
              </div>
            ))}
            <p className="text-[12px] mt-1" style={{ color: 'var(--color-text-tertiary)' }}>{a.basis}</p>
          </dl>
        ) : null}
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" className="jos-btn" disabled={busy} onClick={() => void analyse()}><Sparkles size={15} /> {busy ? 'Reading…' : a ? 'Analyse again' : 'Analyse'}</button>
          <button type="button" className="jos-btn" onClick={() => onScript(v)}><Wand2 size={15} /> Write my own version</button>
          <button type="button" className="jos-btn" aria-label="Remove" onClick={() => void contentApi.removeVideo(v.id).then(onChange, fail)}><Trash2 size={15} /></button>
        </div>
      </div>
      <ScoreView s={v.score} />
    </article>
  );
}

const EMPTY_VIDEO = { platform: 'TikTok', url: '', title: '', creator: '', views: '', likes: '', comments: '', shares: '', followers: '', posted: '', read_at: '', notes: '' };

function AddVideo({ brand, onAdded }: { brand: Brand; onAdded: () => void }) {
  const [f, setF] = useState({ ...EMPTY_VIDEO });
  const [open, setOpen] = useState(false);
  const set = (k: keyof typeof EMPTY_VIDEO) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    try {
      const body: Record<string, string> = { brand_id: brand.id };
      for (const [k, v] of Object.entries(f)) if (v) body[k] = v;
      await contentApi.addVideo(body);
      setF({ ...EMPTY_VIDEO });
      setOpen(false);
      onAdded();
      toast.success('Added.');
    } catch (e) {
      fail(e);
    }
  };
  if (!open) return <button type="button" className="jos-btn" onClick={() => setOpen(true)}><Plus size={15} /> Add a video you found</button>;
  const field = (k: keyof typeof EMPTY_VIDEO, label: string, ph = '', type = 'text') => (
    <label className="grid gap-1">
      <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>{label}</span>
      <input className="jos-input h-9" type={type} value={f[k]} onChange={set(k)} placeholder={ph} />
    </label>
  );
  return (
    <Panel title="Add a video you found" aside={<button type="button" className="jos-btn" onClick={() => setOpen(false)}>Cancel</button>}>
      <p className="text-[13px] mb-3" style={{ color: 'var(--color-text-tertiary)' }}>From TikTok, Instagram, Creative Center or the Meta Ad Library. Type the numbers as you see them; ALFRED keeps the date you read them.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="grid gap-1">
          <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>Platform</span>
          <select className="jos-input h-9" value={f.platform} onChange={set('platform')}>{PLATFORMS.map((p) => <option key={p}>{p}</option>)}</select>
        </label>
        <div className="sm:col-span-2">{field('url', 'Link', 'https://…')}</div>
        <div className="sm:col-span-2">{field('title', 'Title or what it shows')}</div>
        {field('creator', 'Creator')}
        {field('views', 'Views', '1.2M')}
        {field('followers', "Creator's followers", '40K')}
        {field('likes', 'Likes')}
        {field('comments', 'Comments')}
        {field('shares', 'Shares')}
        {field('posted', 'Posted', '', 'date')}
        {field('read_at', 'Numbers read on', '', 'date')}
      </div>
      <label className="grid gap-1 mt-3">
        <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>Your notes: hook, what happens, sound (ALFRED reads these, not the video)</span>
        <textarea className="jos-input min-h-[70px] py-2" value={f.notes} onChange={set('notes')} />
      </label>
      <button type="button" className="jos-btn jos-btn-primary mt-3" disabled={!f.title && !f.url} onClick={() => void save()}>Add</button>
    </Panel>
  );
}

function ResearchTab({ brand, status, onStatus, onScript, goSettings }: { brand: Brand; status: ContentStatus; onStatus: (s: ContentStatus) => void; onScript: (v: Video) => void; goSettings: () => void }) {
  const [videos, setVideos] = useState<Video[] | null>(null);
  const [q, setQ] = useState('');
  const [days, setDays] = useState('30');
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    contentApi.videos(brand.id).then((r) => setVideos(r.videos), fail);
  }, [brand.id]);
  useEffect(load, [load]);
  const search = async () => {
    setBusy(true);
    try {
      const r = await contentApi.trends(brand.id, q, Number(days));
      onStatus({ ...status, ...r.quota });
      toast.success(`${r.videos.length} videos for “${r.query}”.`);
      load();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-5 grid gap-5">
      <Panel
        title={<span className="inline-flex items-center gap-2"><Search size={17} style={{ color: 'var(--color-accent)' }} /> Most-viewed recent YouTube videos</span>}
        aside={status.has_youtube_key && <span className="text-[12px] jos-mono" style={{ color: 'var(--color-text-tertiary)' }}>{status.quota_used.toLocaleString()} / {status.quota_limit.toLocaleString()} units today</span>}
      >
        {!status.has_youtube_key ? (
          <p className="text-[14px]" style={{ color: 'var(--color-text-secondary)' }}>
            Add your free YouTube Data API key first. <button type="button" className="underline" style={{ color: 'var(--color-accent)' }} onClick={goSettings}>Open settings</button>
          </p>
        ) : (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); void search(); }}>
            <input className="jos-input h-10 !w-auto flex-1 min-w-[220px]" value={q} onChange={(e) => setQ(e.target.value)} placeholder={brand.topics[0] ? `e.g. ${brand.topics.join(', ')}` : 'A topic'} />
            <select className="jos-input h-10 !w-auto" value={days} onChange={(e) => setDays(e.target.value)} aria-label="Posted within">
              <option value="7">Last 7 days</option>
              <option value="30">Last 30 days</option>
              <option value="90">Last 90 days</option>
            </select>
            <button type="submit" className="jos-btn jos-btn-primary" disabled={busy}>{busy ? 'Searching…' : 'Search (≈102 units)'}</button>
          </form>
        )}
        <p className="mt-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>
          TikTok and Instagram don't let apps read their public feeds: add what you find there by hand below.
        </p>
      </Panel>
      <AddVideo brand={brand} onAdded={load} />
      {!videos ? <Empty>Loading…</Empty> : videos.length === 0 ? <Empty>No research videos for {brand.name} yet.</Empty> : (
        <div className="grid gap-3">{videos.map((v) => <VideoCard key={v.id} v={v} onChange={load} onScript={onScript} />)}</div>
      )}
    </div>
  );
}

function lines(t: string): string[] {
  return t.split('\n').map((s) => s.trim()).filter(Boolean);
}

function ItemEditor({ item, brand, onSaved, onClose }: { item: ContentItem; brand: Brand; onSaved: (i: ContentItem | null) => void; onClose: () => void }) {
  const s: Script = item.script ?? { hooks: [], beats: [], filming: [], caption: '', hashtags: [], cta: '' };
  const [title, setTitle] = useState(item.title);
  const [hooks, setHooks] = useState(s.hooks.join('\n'));
  const [beats, setBeats] = useState(s.beats.join('\n'));
  const [filming, setFilming] = useState(s.filming.join('\n'));
  const [caption, setCaption] = useState(s.caption);
  const [tags, setTags] = useState(s.hashtags.join(' '));
  const [cta, setCta] = useState(s.cta);
  const [date, setDate] = useState(item.scheduled ?? '');
  const [url, setUrl] = useState(item.posted_url);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const run = async (fn: () => Promise<ContentItem | null>, ok?: string) => {
    setBusy(true);
    try {
      onSaved(await fn());
      if (ok) toast.success(ok);
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const save = () =>
    run(() => contentApi.updateItem(item.id, {
      title,
      script: { hooks: lines(hooks), beats: lines(beats), filming: lines(filming), caption, hashtags: tags.split(/[\s,]+/).filter(Boolean), cta },
    }), 'Saved and checked.');
  const move = (status: string, extra: Record<string, unknown> = {}) => run(() => contentApi.updateItem(item.id, { ...extra, status }));
  const box = (label: string, v: string, set: (s: string) => void, rows = 3) => (
    <label className="grid gap-1">
      <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>{label}</span>
      <textarea className="jos-input py-2" rows={rows} value={v} onChange={(e) => set(e.target.value)} />
    </label>
  );

  return (
    <Panel
      title={<span className="inline-flex items-center gap-2">{STATUSES.find((x) => x.id === item.status)?.label.replace(/s$/, '')}: {item.title}</span>}
      aside={<button type="button" className="jos-btn" onClick={onClose}>Close</button>}
    >
      {brand.regulated && (
        <p className="mb-3 text-[13px] flex items-center gap-2" style={{ color: 'var(--color-accent)' }}>
          <ShieldCheck size={15} /> {brand.name} is regulated: the rules must pass and a named reviewer approves it in the Approvals inbox.
        </p>
      )}
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="grid gap-3">
          <label className="grid gap-1">
            <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>Title</span>
            <input className="jos-input h-9" value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          {box('Hooks (one per line)', hooks, setHooks)}
          {box('Beats (one per line)', beats, setBeats, 5)}
          {box('Filming notes (one per line)', filming, setFilming)}
        </div>
        <div className="grid gap-3 content-start">
          {box('Caption', caption, setCaption, 4)}
          <label className="grid gap-1">
            <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>Hashtags (up to 8)</span>
            <input className="jos-input h-9" value={tags} onChange={(e) => setTags(e.target.value)} />
          </label>
          <label className="grid gap-1">
            <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>Call to action</span>
            <input className="jos-input h-9" value={cta} onChange={(e) => setCta(e.target.value)} />
          </label>
          <div className="pt-1">
            <div className="jos-label mb-1.5">Rules check</div>
            {item.compliance ? <Findings check={item.compliance} /> : <Empty>Not checked yet: write or save a script.</Empty>}
            {item.copy_check && (
              <p className="mt-2 text-[13px]" style={{ color: item.copy_check.ok ? 'var(--color-success)' : 'var(--color-error)' }}>
                {item.copy_check.ok ? 'Original: no runs of 8 words from the example.' : `Copied from the example: ${item.copy_check.copied.map((c) => `“${c}”`).join(' ')}`}
              </p>
            )}
            {item.review && <p className="mt-2 text-[13px]" style={{ color: 'var(--color-success)' }}>Approved by {item.review.by}, {item.review.at.replace('T', ' ')}.</p>}
          </div>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2 pt-4" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
        {item.status !== 'posted' && <button type="button" className="jos-btn" disabled={busy} onClick={() => void save()}>Save</button>}
        <button type="button" className="jos-btn" disabled={busy} onClick={() => void run(() => contentApi.writeScript({ brand_id: item.brand_id, item_id: item.id }), 'New script written.')}>
          <Wand2 size={15} /> {item.script ? 'Rewrite with AI' : 'Write script with AI'}
        </button>
        {item.script && (item.status === 'draft' || item.status === 'idea') && (
          <button type="button" className="jos-btn jos-btn-primary" disabled={busy} onClick={() => void run(() => contentApi.submit(item.id), brand.regulated ? 'Sent to the Approvals inbox for review.' : 'Ready for your review.')}>
            Send for review
          </button>
        )}
        {item.status === 'in_review' && !brand.regulated && <button type="button" className="jos-btn jos-btn-primary" disabled={busy} onClick={() => void move('approved')}>Approve</button>}
        {item.status === 'in_review' && brand.regulated && <button type="button" className="jos-btn" onClick={() => navigate('/approvals')}>Open Approvals</button>}
        {(item.status === 'approved' || item.status === 'scheduled') && (
          <>
            <input className="jos-input h-9 !w-44" type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Post on" />
            <button type="button" className="jos-btn" disabled={busy || !date} onClick={() => void move('scheduled', { scheduled: date })}>Schedule</button>
            <input className="jos-input h-9 !w-64 max-w-full" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Link once posted" />
            <button type="button" className="jos-btn" disabled={busy} onClick={() => void move('posted', { posted_url: url })}>Mark posted</button>
          </>
        )}
        {item.status !== 'draft' && item.status !== 'idea' && item.status !== 'posted' && (
          <button type="button" className="jos-btn" disabled={busy} onClick={() => void move('draft')}>Back to draft</button>
        )}
        {item.script && (
          <button type="button" className="jos-btn" onClick={() => void navigator.clipboard.writeText(scriptText(item.title, item.script!)).then(() => toast.success('Copied.'))}>
            <Copy size={15} /> Copy
          </button>
        )}
        <button type="button" className="jos-btn ml-auto" aria-label="Delete" onClick={() => window.confirm('Delete this item?') && void run(async () => { await contentApi.removeItem(item.id); return null; })}>
          <Trash2 size={15} />
        </button>
      </div>
      <p className="mt-2 text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>ALFRED never posts. Scheduling is your plan; publish it yourself, then mark it posted.</p>
    </Panel>
  );
}

function LibraryTab({ brand, brands, openId, onOpened }: { brand: Brand; brands: Brand[]; openId: string; onOpened: () => void }) {
  const [items, setItems] = useState<ContentItem[] | null>(null);
  const [open, setOpen] = useState<string>(openId);
  const [idea, setIdea] = useState('');
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    contentApi.items(brand.id).then((r) => setItems(r.items), fail);
  }, [brand.id]);
  useEffect(load, [load]);
  useEffect(() => {
    if (openId) {
      setOpen(openId);
      onOpened();
    }
  }, [openId, onOpened]);
  const write = async () => {
    setBusy(true);
    try {
      const it = await contentApi.writeScript({ brand_id: brand.id, idea });
      setIdea('');
      setOpen(it.id);
      load();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const addIdea = async () => {
    try {
      await contentApi.addIdea(brand.id, idea);
      setIdea('');
      load();
    } catch (e) {
      fail(e);
    }
  };
  const current = items?.find((i) => i.id === open);
  return (
    <div className="mt-5 grid gap-5">
      <Panel>
        <div className="flex flex-wrap items-center gap-2">
          <input className="jos-input h-10 !w-auto flex-1 min-w-[240px]" value={idea} onChange={(e) => setIdea(e.target.value)} placeholder={`An idea for ${brand.name}…`} />
          <button type="button" className="jos-btn" disabled={!idea.trim()} onClick={() => void addIdea()}><Plus size={15} /> Save idea</button>
          <button type="button" className="jos-btn jos-btn-primary" disabled={busy || !idea.trim()} onClick={() => void write()}><Wand2 size={15} /> {busy ? 'Writing…' : 'Write script'}</button>
        </div>
      </Panel>
      {current && (
        <ItemEditor
          key={current.id + current.updated}
          item={current}
          brand={brands.find((b) => b.id === current.brand_id) ?? brand}
          onSaved={(i) => { if (!i) setOpen(''); load(); }}
          onClose={() => setOpen('')}
        />
      )}
      {!items ? <Empty>Loading…</Empty> : (
        <div className="grid gap-3 grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 items-start">
          {STATUSES.map((st) => {
            const list = items.filter((i) => i.status === st.id);
            return (
              <section key={st.id} className="jos-panel p-3 min-w-0 overflow-hidden">
                <div className="flex items-center justify-between mb-2">
                  <span className="jos-label">{st.label}</span>
                  <span className="jos-mono text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{list.length}</span>
                </div>
                <ul className="grid gap-1.5">
                  {list.map((i) => (
                    <li key={i.id} className="min-w-0">
                      <button type="button" className="block w-full min-w-0 overflow-hidden text-left rounded-lg p-2 text-[13px] cursor-pointer" onClick={() => setOpen(i.id)}
                        style={{ background: open === i.id ? 'rgba(128,220,232,0.12)' : 'rgba(128,220,232,0.04)', color: 'var(--color-text)' }}>
                        <span className="block truncate">{i.title}</span>
                        <span className="block truncate text-[11px] mt-0.5" style={{ color: i.compliance?.blocked ? 'var(--color-error)' : 'var(--color-text-tertiary)' }}>
                          {[i.platform, i.scheduled, i.compliance?.blocked ? 'rules block it' : i.compliance && !i.compliance.ok ? 'check flags' : ''].filter(Boolean).join(' · ') || ' '}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}

function CalendarTab({ brands }: { brands: Brand[] }) {
  const [month, setMonth] = useState(localToday().slice(0, 7));
  const [items, setItems] = useState<Awaited<ReturnType<typeof contentApi.calendar>>['items'] | null>(null);
  useEffect(() => {
    contentApi.calendar(month).then((r) => setItems(r.items), fail);
  }, [month]);
  const weeks = useMemo(() => monthGrid(month), [month]);
  const today = localToday();
  const name = new Date(`${month}-01T00:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
  return (
    <Panel
      className="mt-5"
      title={<span className="inline-flex items-center gap-2"><CalendarDays size={17} style={{ color: 'var(--color-accent)' }} /> {name}</span>}
      aside={
        <div className="flex gap-1">
          <button type="button" className="jos-btn" aria-label="Previous month" onClick={() => setMonth(shiftMonth(month, -1))}><ChevronLeft size={16} /></button>
          <button type="button" className="jos-btn" aria-label="Next month" onClick={() => setMonth(shiftMonth(month, 1))}><ChevronRight size={16} /></button>
        </div>
      }
    >
      <div className="grid grid-cols-7 gap-1 text-[12px]">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <div key={d} className="jos-label px-1">{d}</div>)}
        {weeks.flat().map((d, k) => (
          <div key={k} className="min-h-[86px] rounded-lg p-1.5" style={{ background: d ? 'rgba(128,220,232,0.03)' : 'transparent', outline: d === today ? '1px solid var(--color-accent)' : 'none' }}>
            {d && <div className="jos-mono text-[11px]" style={{ color: 'var(--color-text-tertiary)' }}>{Number(d.slice(8))}</div>}
            {(items ?? []).filter((i) => i.scheduled === d).map((i) => (
              <div key={i.id} className="mt-1 rounded px-1.5 py-0.5 truncate" title={`${i.title} · ${brands.find((b) => b.id === i.brand_id)?.name ?? ''}`}
                style={{ background: i.status === 'posted' ? 'rgba(118,188,164,0.16)' : 'rgba(128,220,232,0.12)', color: 'var(--color-text)' }}>
                {i.status === 'posted' ? '✓ ' : ''}{i.title}
              </div>
            ))}
          </div>
        ))}
      </div>
      {items && items.length === 0 && <Empty>Nothing scheduled this month. Approved posts get a date in the Library.</Empty>}
    </Panel>
  );
}

function ResultsTab() {
  const [data, setData] = useState<OwnSummary[] | null>(null);
  const [platform, setPlatform] = useState('TikTok');
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    contentApi.own().then((r) => setData(r.platforms), fail);
  }, []);
  const pick = async (file: File | undefined) => {
    if (!file) return;
    try {
      const r = await contentApi.importOwn(platform, await file.text());
      setData(r.summary);
      toast.success(`${r.posts} posts read${r.skipped ? `, ${r.skipped} rows skipped` : ''}.`);
    } catch (e) {
      fail(e);
    } finally {
      if (ref.current) ref.current.value = '';
    }
  };
  return (
    <div className="mt-5 grid gap-5">
      <Panel title="Your own results">
        <p className="text-[13px] mb-3" style={{ color: 'var(--color-text-tertiary)' }}>
          Export your post analytics as CSV (TikTok Studio, Instagram Professional dashboard or Meta Business Suite) and import it here. Reading your accounts directly needs each platform's app review: planned for later.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <select className="jos-input h-10 !w-auto" value={platform} onChange={(e) => setPlatform(e.target.value)} aria-label="Platform">{PLATFORMS.map((p) => <option key={p}>{p}</option>)}</select>
          <input ref={ref} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => void pick(e.target.files?.[0])} />
          <button type="button" className="jos-btn jos-btn-primary" onClick={() => ref.current?.click()}>Choose CSV</button>
        </div>
      </Panel>
      {!data ? <Empty>Loading…</Empty> : data.length === 0 ? <Empty>No results imported yet.</Empty> : data.map((s) => (
        <Panel key={s.platform} title={s.platform} aside={<span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{s.read_from}</span>}>
          <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
            {([['Posts', String(s.posts)], ['Average views (last 30)', compact(s.avg_views)], ['Median views', compact(s.median_views)], ['Best day', s.best_day ?? 'Not enough posts']] as const).map(([k, v]) => (
              <div key={k}><div className="jos-label">{k}</div><div className="mt-1 text-[20px] font-semibold jos-mono" style={{ color: 'var(--color-text)' }}>{v}</div></div>
            ))}
          </div>
          <div className="mt-4 jos-label">Top posts</div>
          <ul className="mt-1">
            {s.top.map((p, k) => (
              <li key={k} className="flex items-center gap-3 py-1.5 text-[14px]" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
                <span className="flex-1 truncate" style={{ color: 'var(--color-text)' }}>{p.title || '(no title)'}</span>
                <span className="jos-mono text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{p.date}</span>
                <span className="jos-mono w-16 text-right">{compact(p.views)}</span>
                <span className="jos-mono w-16 text-right" style={{ color: 'var(--color-text-secondary)' }}>{p.engagement === null ? '—' : `${(p.engagement * 100).toFixed(1)}%`}</span>
              </li>
            ))}
          </ul>
        </Panel>
      ))}
    </div>
  );
}

function CheckTab({ brands, brand }: { brands: Brand[]; brand: Brand }) {
  const [bid, setBid] = useState(brand.id);
  const [text, setText] = useState('');
  const [ai, setAi] = useState(false);
  const [res, setRes] = useState<Check | null>(null);
  const b = brands.find((x) => x.id === bid);
  return (
    <Panel className="mt-5" title={<span className="inline-flex items-center gap-2"><ShieldCheck size={17} style={{ color: 'var(--color-accent)' }} /> Check a caption or script</span>}>
      <div className="flex flex-wrap items-center gap-3 mb-3">
        <select className="jos-input h-9 !w-auto" value={bid} onChange={(e) => setBid(e.target.value)} aria-label="Brand">{brands.map((x) => <option key={x.id} value={x.id}>{x.name}{x.regulated ? ' (regulated)' : ''}</option>)}</select>
        {b?.regulated && (
          <label className="flex items-center gap-2 text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>
            <input type="checkbox" checked={ai} onChange={(e) => setAi(e.target.checked)} /> Also ask the AI model
          </label>
        )}
      </div>
      <textarea className="jos-input w-full min-h-[140px] py-2" value={text} onChange={(e) => setText(e.target.value)} maxLength={6000} placeholder="Paste a caption or script" />
      <button type="button" className="jos-btn jos-btn-primary mt-2" disabled={!text.trim()} onClick={() => void contentApi.check(text, bid, ai).then(setRes, fail)}>Check</button>
      {res && <div className="mt-4"><Findings check={res} /></div>}
    </Panel>
  );
}

function BrandForm({ brand, onSaved }: { brand: Brand; onSaved: () => void }) {
  const [f, setF] = useState({ name: brand.name, audience: brand.audience, voice: brand.voice, avoid: brand.avoid, topics: brand.topics.join(', ') });
  const [platforms, setPlatforms] = useState<string[]>(brand.platforms);
  const save = async () => {
    try {
      await contentApi.updateBrand(brand.id, { ...f, topics: f.topics.split(',').map((t) => t.trim()).filter(Boolean), platforms });
      onSaved();
      toast.success('Saved.');
    } catch (e) {
      fail(e);
    }
  };
  const row = (k: keyof typeof f, label: string, area = false) => (
    <label className="grid gap-1">
      <span className="text-[12px]" style={{ color: 'var(--color-text-secondary)' }}>{label}</span>
      {area ? <textarea className="jos-input py-2" rows={2} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /> : <input className="jos-input h-9" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />}
    </label>
  );
  return (
    <Panel title={brand.name} aside={brand.regulated && <span className="text-[12px] inline-flex items-center gap-1" style={{ color: 'var(--color-accent)' }}><ShieldCheck size={14} /> Regulated</span>}>
      <div className="grid gap-3">
        {row('name', 'Name')}
        {row('audience', 'Audience', true)}
        {row('voice', 'Voice', true)}
        {row('topics', 'Topics (comma-separated; used for search and the fit score)')}
        {row('avoid', 'Never say', true)}
        <div className="flex flex-wrap gap-3 text-[13px]" style={{ color: 'var(--color-text-secondary)' }}>
          {PLATFORMS.filter((p) => p !== 'Other').map((p) => (
            <label key={p} className="flex items-center gap-1.5">
              <input type="checkbox" checked={platforms.includes(p)} onChange={(e) => setPlatforms(e.target.checked ? [...platforms, p] : platforms.filter((x) => x !== p))} /> {p}
            </label>
          ))}
        </div>
        <div className="flex gap-2">
          <button type="button" className="jos-btn jos-btn-primary" onClick={() => void save()}>Save</button>
          <button type="button" className="jos-btn" onClick={() => window.confirm(`Delete ${brand.name} with its research and library?`) && void contentApi.removeBrand(brand.id).then(onSaved, fail)}><Trash2 size={15} /> Delete</button>
        </div>
      </div>
    </Panel>
  );
}

function NewBrand({ onAdded }: { onAdded: (b: Brand) => void }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {DIVISIONS.map((d) => (
        <button key={d.id} type="button" className="jos-panel p-4 text-left cursor-pointer hover:brightness-110" onClick={() => void contentApi.addBrand(d.id).then(onAdded, fail)}>
          <div className="text-[15px] font-semibold" style={{ color: 'var(--color-text)' }}>{d.label}</div>
          <div className="mt-1 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>{d.hint}</div>
        </button>
      ))}
    </div>
  );
}

function SettingsTab({ brands, status, onStatus, reload }: { brands: Brand[]; status: ContentStatus; onStatus: (s: ContentStatus) => void; reload: () => void }) {
  const [key, setKey] = useState('');
  const [region, setRegion] = useState(status.region);
  return (
    <div className="mt-5 grid gap-5">
      <div className="grid gap-5 lg:grid-cols-2 items-start">
        <Panel title={<span className="inline-flex items-center gap-2"><KeyRound size={17} style={{ color: 'var(--color-accent)' }} /> YouTube Data API key</span>}>
          <p className="text-[13px] mb-3" style={{ color: 'var(--color-text-tertiary)' }}>
            Free: in Google Cloud Console create a project, enable “YouTube Data API v3”, then Credentials → Create API key. Restrict it to that API. 10,000 units a day; ALFRED stops at 9,500.
          </p>
          <div className="flex gap-2">
            <input className="jos-input h-10 !w-auto flex-1 min-w-[220px] jos-mono" type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder={status.has_youtube_key ? 'Saved. Paste a new key to replace it' : 'Paste the key'} autoComplete="off" />
            <button type="button" className="jos-btn jos-btn-primary" disabled={!key} onClick={() => void contentApi.setKey(key).then((s) => { onStatus({ ...status, ...s }); setKey(''); toast.success('Key saved.'); }, fail)}>Save</button>
          </div>
          <div className="mt-3 flex items-center gap-2">
            <input className="jos-input h-9 !w-20 uppercase" maxLength={2} value={region} onChange={(e) => setRegion(e.target.value)} placeholder="US" aria-label="Country" />
            <button type="button" className="jos-btn" onClick={() => void contentApi.setRegion(region).then((s) => { onStatus({ ...status, ...s }); toast.success('Saved.'); }, fail)}>Search in this country</button>
          </div>
        </Panel>
        <Panel title="Add a brand"><NewBrand onAdded={() => reload()} /></Panel>
      </div>
      <div className="grid gap-5 lg:grid-cols-2 items-start">{brands.map((b) => <BrandForm key={b.id} brand={b} onSaved={reload} />)}</div>
      <Panel title="Erase">
        <p className="text-[13px] mb-3" style={{ color: 'var(--color-text-tertiary)' }}>Deletes every brand, research video, script and plan in this workspace from this PC.</p>
        <button type="button" className="jos-btn" onClick={() => window.prompt('Type ERASE to delete all content data in this workspace.') === 'ERASE' && void contentApi.erase().then((s) => { onStatus({ ...status, ...s }); reload(); }, fail)}>
          <Trash2 size={15} /> Erase content data
        </button>
      </Panel>
    </div>
  );
}

export function ContentPage() {
  const refreshModules = useModules((s) => s.refresh);
  const reloadPrompts = useProfile((s) => s.reloadPrompts);
  const [status, setStatus] = useState<ContentStatus | null>(null);
  const [brands, setBrands] = useState<Brand[] | null>(null);
  const [bid, setBid] = useState('');
  const [tab, setTab] = useState<Tab>('research');
  const [openItem, setOpenItem] = useState('');
  const [error, setError] = useState('');

  const loadBrands = useCallback(() => {
    contentApi.brands().then((r) => {
      setBrands(r.brands);
      setBid((b) => (r.brands.some((x) => x.id === b) ? b : r.brands[0]?.id ?? ''));
    }, fail);
  }, []);

  useEffect(() => {
    contentApi.status().then(setStatus).catch((e) => setError(errorText(e)));
  }, []);
  useEffect(() => {
    if (status?.enabled) loadBrands();
  }, [status?.enabled, loadBrands]);

  const brand = brands?.find((b) => b.id === bid);

  const scriptFrom = async (v: Video) => {
    try {
      const it = await contentApi.writeScript({ brand_id: v.brand_id, video_id: v.id });
      setOpenItem(it.id);
      setTab('library');
      toast.success('Script written from the idea, in new words.');
    } catch (e) {
      fail(e);
    }
  };
  const clearOpen = useCallback(() => setOpenItem(''), []);

  if (!status) {
    return <Page label="Create" title="Content">{error ? <p className="mt-6" style={{ color: 'var(--color-error)' }}>{error}</p> : <Empty>Loading…</Empty>}</Page>;
  }
  if (!status.enabled) {
    return (
      <Page label="Create" title="Content" intro={INTRO}>
        <Panel className="mt-6">
          <p className="text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>The Content module is off in this workspace.</p>
          <button type="button" className="jos-btn jos-btn-primary mt-4" onClick={async () => {
            try {
              await modulesApi.toggle('content', true);
              setStatus(await contentApi.status());
              void refreshModules();
              void reloadPrompts();
            } catch (e) {
              fail(e);
            }
          }}>Switch it on</button>
        </Panel>
      </Page>
    );
  }
  if (!brands) return <Page label="Create" title="Content"><Empty>Loading…</Empty></Page>;
  if (brands.length === 0) {
    return (
      <Page label="Create" title="Content" intro={INTRO}>
        <Panel className="mt-6" title="Start with a brand">
          <p className="text-[14px] mb-4" style={{ color: 'var(--color-text-secondary)' }}>Each brand keeps its own audience, voice, topics and rules. You can change everything after.</p>
          <NewBrand onAdded={(b) => { setBid(b.id); loadBrands(); }} />
        </Panel>
      </Page>
    );
  }

  return (
    <Page
      wide
      label="Create"
      title="Content"
      intro={INTRO}
      actions={
        <select className="jos-input h-10 !w-auto" value={bid} onChange={(e) => setBid(e.target.value)} aria-label="Brand">
          {brands.map((b) => <option key={b.id} value={b.id}>{b.name}{b.regulated ? ' (regulated)' : ''}</option>)}
        </select>
      }
    >
      <div className="mt-6">
        <Segmented
          value={tab}
          options={[{ id: 'research', label: 'Research' }, { id: 'library', label: 'Library' }, { id: 'calendar', label: 'Calendar' }, { id: 'results', label: 'My results' }, { id: 'check', label: 'Rules check' }, { id: 'settings', label: 'Brands and keys' }]}
          onChange={setTab}
        />
      </div>
      {!status.writer && tab !== 'settings' && (
        <p className="mt-3 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>No AI model is running: research and the rules check work; analysis and scripts need a model.</p>
      )}
      {brand && tab === 'research' && <ResearchTab brand={brand} status={status} onStatus={setStatus} onScript={(v) => void scriptFrom(v)} goSettings={() => setTab('settings')} />}
      {brand && tab === 'library' && <LibraryTab brand={brand} brands={brands} openId={openItem} onOpened={clearOpen} />}
      {tab === 'calendar' && <CalendarTab brands={brands} />}
      {tab === 'results' && <ResultsTab />}
      {brand && tab === 'check' && <CheckTab brands={brands} brand={brand} />}
      {tab === 'settings' && <SettingsTab brands={brands} status={status} onStatus={setStatus} reload={loadBrands} />}
    </Page>
  );
}
