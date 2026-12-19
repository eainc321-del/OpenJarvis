// jarvis-os: alerts from the modules pop up once, in the app and on screen.
import { useEffect } from 'react';
import { useNavigate } from 'react-router';
import { toast } from 'sonner';
import { modulesApi, type Alert } from './api';
import { useModules } from './state';

const POLL_MS = 60_000;
const MAX_TOASTS = 3;

function popUp(a: Alert, open: () => void): void {
  if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return;
  if (!document.hidden && document.hasFocus()) return;
  try {
    const n = new Notification(a.title, { body: a.body, tag: a.id });
    n.onclick = () => {
      window.focus();
      open();
      n.close();
    };
  } catch {
    // Some browsers only allow notifications from a service worker.
  }
}

/** Check for new alerts every minute while the app is open. */
export function useModuleAlerts(active: boolean): void {
  const navigate = useNavigate();
  const refresh = useModules((s) => s.refresh);

  useEffect(() => {
    if (!active) return;
    let stopped = false;
    const check = async () => {
      await refresh();
      let alerts: Alert[] = [];
      try {
        alerts = (await modulesApi.alerts(true, document.visibilityState === 'visible')).alerts;
      } catch {
        return;
      }
      if (stopped || alerts.length === 0) return;
      // Pop-ups just recorded count as unread in the bell.
      void refresh();
      alerts.slice(0, MAX_TOASTS).forEach((a) => {
        const open = () => navigate(a.link);
        const long = a.kind === 'briefing';
        toast(a.title, { description: a.body, action: { label: 'Open', onClick: open }, duration: long ? 60_000 : 10_000 });
        popUp(a, open);
      });
      if (alerts.length > MAX_TOASTS) {
        toast(`${alerts.length - MAX_TOASTS} more alerts`, { action: { label: 'See all', onClick: () => navigate('/notifications') } });
      }
    };
    void check();
    const t = window.setInterval(() => void check(), POLL_MS);
    return () => {
      stopped = true;
      window.clearInterval(t);
    };
  }, [active, navigate, refresh]);
}
