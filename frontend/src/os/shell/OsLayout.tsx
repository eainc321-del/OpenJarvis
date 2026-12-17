import { useEffect, useState } from 'react';
import { Outlet } from 'react-router';
import { ApprovalBell } from '../../components/ApprovalBell';
import { checkHealth } from '../../lib/api';
import { useAppStore } from '../../lib/store';
import { useCoreStore } from '../core/core-state';
import { LoadingScreen, OfflineScreen, SetupScreen } from '../personal/Onboarding';
import { useProfile } from '../personal/profile';
import { Rail } from './Rail';
import { TopBar } from './TopBar';
import { useWakeEvents } from '../voice/wakeEvents';
import { useModuleAlerts } from '../modules/alerts';

/** jarvis-os: the OS shell. Replaces the upstream Layout. */
export function OsLayout() {
  const phase = useProfile((s) => s.phase);
  const boot = useProfile((s) => s.boot);
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);
  const isStreaming = useAppStore((s) => s.streamState.isStreaming);
  const setLive = useCoreStore((s) => s.setLive);
  const owner = useCoreStore((s) => s.owner);
  const assistantName = useProfile((s) => s.assistantName);

  // "Hey Alfred" from the background listener wakes this window.
  useWakeEvents(phase === 'ready');
  // Late orders, low stock, approvals waiting: pop up once each.
  useModuleAlerts(phase === 'ready');
  // The listener finds this window by its title.
  useEffect(() => {
    document.title = assistantName;
  }, [assistantName]);

  useEffect(() => {
    void boot();
  }, [boot]);

  useEffect(() => {
    const check = () => checkHealth().then(setApiReachable);
    check();
    const interval = setInterval(check, 30000);
    window.addEventListener('focus', check);
    return () => {
      clearInterval(interval);
      window.removeEventListener('focus', check);
    };
  }, []);

  // The core mirrors what the system is doing.
  // A voice conversation reports its own state (listening, speaking, …).
  useEffect(() => {
    if (owner === 'voice') return;
    setLive(isStreaming ? 'thinking' : apiReachable === false ? 'error' : 'idle');
  }, [isStreaming, apiReachable, setLive, owner]);

  if (phase === 'loading') return <LoadingScreen />;
  if (phase === 'offline') return <OfflineScreen />;
  if (phase === 'setup') return <SetupScreen />;

  return (
    <div className="jos-root relative flex h-full w-full overflow-hidden">
      <div className="jos-backdrop" aria-hidden="true" />
      <Rail />
      <div className="relative z-10 flex flex-col flex-1 min-w-0 h-full">
        <TopBar apiReachable={apiReachable} />
        <ApprovalBell />
        <main className="flex-1 min-h-0 flex flex-col overflow-hidden">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
