import { useEffect, useState } from 'react';
import { Outlet } from 'react-router';
import { ApprovalBell } from '../../components/ApprovalBell';
import { checkHealth } from '../../lib/api';
import { useAppStore } from '../../lib/store';
import { useCoreStore } from '../core/core-state';
import { LoadingScreen, OfflineScreen, ProfilePicker, SetupScreen } from '../workspace/Onboarding';
import { useSession } from '../workspace/session';
import { Rail } from './Rail';
import { TopBar } from './TopBar';

/** jarvis-os: the OS shell. Replaces the upstream Layout. */
export function OsLayout() {
  const phase = useSession((s) => s.phase);
  const boot = useSession((s) => s.boot);
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);
  const isStreaming = useAppStore((s) => s.streamState.isStreaming);
  const setLive = useCoreStore((s) => s.setLive);

  useEffect(() => {
    boot().catch(() => useSession.setState({ phase: 'offline' }));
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
  useEffect(() => {
    setLive(isStreaming ? 'thinking' : apiReachable === false ? 'error' : 'idle');
  }, [isStreaming, apiReachable, setLive]);

  if (phase === 'loading') return <LoadingScreen />;
  if (phase === 'offline') return <OfflineScreen />;
  if (phase === 'setup') return <SetupScreen />;
  if (phase === 'choose-profile') return <ProfilePicker />;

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
