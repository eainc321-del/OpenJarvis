import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { Bell, BellOff, CheckCheck, Moon } from 'lucide-react';
import { toast } from 'sonner';
import { modulesApi, type NotificationItem, type NotificationSettings, type Priority } from '../modules/api';
import { useModules } from '../modules/state';
import { Row, Toggle } from '../ui/form';
import { Empty, Page, Panel, errorText } from '../ui/page';

export const PRIORITY_INFO: Record<Priority, { label: string; hint: string; color: string }> = {
  critical: { label: 'Critical', hint: 'Pops up, even in quiet hours and over the daily limit', color: 'var(--color-error)' },
  high: { label: 'High', hint: 'Pops up', color: 'var(--color-warning)' },
  medium: { label: 'Medium', hint: 'Pops up', color: 'var(--color-accent)' },
  info: { label: 'Info', hint: 'Listed here only', color: 'var(--color-text-secondary)' },
  daily: { label: 'Daily briefing', hint: 'Saved for the daily briefing', color: 'var(--color-text-tertiary)' },
  weekly: { label: 'Weekly', hint: 'Saved for a weekly summary', color: 'var(--color-text-tertiary)' },
  off: { label: 'Off', hint: 'Not recorded', color: 'var(--color-text-tertiary)' },
};

const CHOICES: Priority[] = ['critical', 'high', 'medium', 'info', 'daily', 'weekly', 'off'];

function when(iso: string): string {
  const d = new Date(iso);
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? `Today ${time}` : `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })} ${time}`;
}

export function NotificationsPage() {
  const navigate = useNavigate();
  const setUnread = useModules((s) => s.setUnread);
  const [items, setItems] = useState<NotificationItem[] | null>(null);
  const [quietNow, setQuietNow] = useState(false);
  const [settings, setSettings] = useState<NotificationSettings | null>(null);
  const [cap, setCap] = useState('');

  const load = useCallback(async () => {
    try {
      const r = await modulesApi.notifications();
      setItems(r.items);
      setUnread(r.unread);
      setQuietNow(r.quiet_now);
    } catch (e) {
      toast.error(errorText(e));
      setItems([]);
    }
  }, [setUnread]);

  useEffect(() => {
    void load();
    modulesApi.notificationSettings().then((s) => {
      setSettings(s);
      setCap(String(s.daily_cap));
    }).catch(() => undefined);
    const t = window.setInterval(() => void load(), 30000);
    return () => window.clearInterval(t);
  }, [load]);

  const save = async (change: Parameters<typeof modulesApi.saveNotificationSettings>[0]) => {
    try {
      const s = await modulesApi.saveNotificationSettings(change);
      setSettings(s);
      setCap(String(s.daily_cap));
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const markAll = async () => {
    try {
      setUnread((await modulesApi.markRead()).unread);
      void load();
    } catch (e) {
      toast.error(errorText(e));
    }
  };

  const open = async (n: NotificationItem) => {
    if (!n.read) {
      try {
        setUnread((await modulesApi.markRead([n.id])).unread);
      } catch {
        /* still open it */
      }
    }
    navigate(n.link || '/');
  };

  const unreadCount = (items ?? []).filter((i) => !i.read).length;

  return (
    <Page
      label="Inbox"
      title="Notifications"
      intro="Everything ALFRED flagged, from every workspace. Choose below how loudly each kind reaches you. Nothing here is sent anywhere: it stays on this computer."
      actions={unreadCount > 0 ? (
        <button type="button" className="jos-btn" onClick={() => void markAll()}><CheckCheck size={15} /> Mark all read</button>
      ) : undefined}
    >
      {quietNow && (
        <div className="mt-5 flex items-center gap-2 text-[14px] px-4 py-3 rounded-xl" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}>
          <Moon size={15} /> Quiet hours: only critical alerts pop up right now. The rest wait here.
        </div>
      )}

      <div className="mt-5 grid gap-2">
        {items === null ? <Empty>Loading…</Empty> : items.length === 0 ? (
          <div className="jos-panel p-8 grid place-items-center text-center">
            <Bell size={26} style={{ color: 'var(--color-text-tertiary)' }} />
            <p className="mt-3 text-[15px]" style={{ color: 'var(--color-text)' }}>No notifications yet.</p>
            <p className="mt-1 text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>Late orders, low stock, price alerts and approvals show up here.</p>
          </div>
        ) : items.map((n) => (
          <button
            key={n.id}
            type="button"
            onClick={() => void open(n)}
            className="jos-panel p-4 flex items-start gap-3 text-left cursor-pointer hover:bg-[rgba(128,220,232,0.04)]"
            data-notification={n.category}
          >
            <span className="jos-dot mt-2 shrink-0" style={{ background: n.read ? 'transparent' : PRIORITY_INFO[n.priority].color, border: n.read ? '1px solid var(--color-border)' : undefined }} />
            <span className="flex-1 min-w-0">
              <span className="flex items-center gap-2 flex-wrap">
                <span className="text-[15px]" style={{ color: 'var(--color-text)', fontWeight: n.read ? 400 : 500 }}>{n.title}</span>
                <span className="text-[11px] px-1.5 rounded-full" style={{ color: PRIORITY_INFO[n.priority].color, border: '1px solid var(--color-border)' }}>{PRIORITY_INFO[n.priority].label}</span>
                {n.workspace_name && <span className="text-[12px]" style={{ color: 'var(--color-text-tertiary)' }}>{n.workspace_name}</span>}
              </span>
              <span className="block text-[14px] mt-0.5" style={{ color: 'var(--color-text-secondary)' }}>{n.body}</span>
            </span>
            <span className="text-[12px] shrink-0" style={{ color: 'var(--color-text-tertiary)' }}>{when(n.at)}</span>
          </button>
        ))}
      </div>

      {settings && (
        <Panel className="mt-8" title="How each kind reaches you">
          <div>
            {settings.categories.map((c) => (
              <Row key={c.id} label={c.label} hint={PRIORITY_INFO[c.priority].hint}>
                <select
                  className="jos-input h-9 w-52"
                  aria-label={`Priority for ${c.label}`}
                  value={c.priority}
                  onChange={(e) => void save({ categories: { [c.id]: e.target.value as Priority } })}
                >
                  {CHOICES.map((p) => <option key={p} value={p}>{PRIORITY_INFO[p].label}{p === c.default ? ' (default)' : ''}</option>)}
                </select>
              </Row>
            ))}
            <Row label="Quiet hours" hint="Only critical alerts pop up during these hours. Everything else waits in this list.">
              <div className="flex items-center gap-3 flex-wrap">
                <Toggle label="Quiet hours" checked={settings.quiet.enabled} onChange={(v) => void save({ quiet: { ...settings.quiet, enabled: v } })} />
                <input type="time" className="jos-input h-9 w-32" aria-label="Quiet from" value={settings.quiet.start} disabled={!settings.quiet.enabled}
                  onChange={(e) => e.target.value && void save({ quiet: { ...settings.quiet, start: e.target.value } })} />
                <span style={{ color: 'var(--color-text-tertiary)' }}>to</span>
                <input type="time" className="jos-input h-9 w-32" aria-label="Quiet until" value={settings.quiet.end} disabled={!settings.quiet.enabled}
                  onChange={(e) => e.target.value && void save({ quiet: { ...settings.quiet, end: e.target.value } })} />
              </div>
            </Row>
            <Row label="Daily pop-up limit" hint="After this many pop-ups in a day, the rest only show here. Critical alerts always pop up.">
              <div className="flex items-center gap-2">
                <input type="number" min={0} max={500} className="jos-input h-9 w-24" aria-label="Daily pop-up limit" value={cap}
                  onChange={(e) => setCap(e.target.value)}
                  onBlur={() => { const n = Number(cap); if (cap.trim() !== "" && n >= 0 && n <= 500 && n !== settings.daily_cap) void save({ daily_cap: n }); else setCap(String(settings.daily_cap)); }} />
                <span className="text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>a day</span>
              </div>
            </Row>
          </div>
        </Panel>
      )}

      <p className="mt-6 flex items-center gap-1.5 text-[13px]" style={{ color: 'var(--color-text-tertiary)' }}>
        <BellOff size={12} /> Pop-ups on your screen also need the browser’s permission (Settings → Modules).
      </p>
    </Page>
  );
}
