import { useEffect, useRef, useState } from 'react';
import { Outlet } from 'react-router';
import { ApprovalBell } from '../../components/ApprovalBell';
import { checkHealth } from '../../lib/api';
import { useAppStore } from '../../lib/store';
import { streamingState, useCoreStore } from '../core/core-state';
import { useModules } from '../modules/state';
import { LoadingScreen, OfflineScreen, SetupScreen } from '../personal/Onboarding';
import { useProfile } from '../personal/profile';
import { Rail } from './Rail';
import { TopBar } from './TopBar';
import { useWakeEvents } from '../voice/wakeEvents';
import { useModuleAlerts } from '../modules/alerts';
import { SignInScreen } from '../hosted/SignInScreen';
import { useHosted } from '../hosted/session';

/** jarvis-os: the OS shell. Replaces the upstream Layout. */
export function OsLayout() {
  const phase = useProfile((s) => s.phase);
  const boot = useProfile((s) => s.boot);
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);
  const isStreaming = useAppStore((s) => s.streamState.isStreaming);
  const toolCalls = useAppStore((s) => s.streamState.activeToolCalls);
  const pending = useModules((s) => s.pending);
  // Pages remount when the workspace changes, so they load its data.
  const generation = useModules((s) => s.generation);
  const [justDone, setJustDone] = useState(false);
  const wasStreaming = useRef(false);
  const setLive = useCoreStore((s) => s.setLive);
  const owner = useCoreStore((s) => s.owner);
  const assistantName = useProfile((s) => s.assistantName);
  // A shared hosted ALFRED asks who you are first (ADR 0021).
  const hosted = useHosted((s) => s.phase);
  const loadHosted = useHosted((s) => s.load);

  // "Hey Alfred" from the background listener wakes this window.
  useWakeEvents(phase === 'ready');
  // Late orders, low stock, approvals waiting: pop up once each.
  useModuleAlerts(phase === 'ready');
  // The listener finds this window by its title.
  useEffect(() => {
    document.title = assistantName;
  }, [assistantName]);

  useEffect(() => {
    void loadHosted();
  }, [loadHosted]);

  useEffect(() => {
    if (hosted === 'local' || hosted === 'signed-in') void boot();
  }, [boot, hosted]);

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
  // A finished reply shows "done" for a moment.
  useEffect(() => {
    if (wasStreaming.current && !isStreaming) {
      setJustDone(true);
      const t = window.setTimeout(() => setJustDone(false), 2500);
      wasStreaming.current = false;
      return () => window.clearTimeout(t);
    }
    wasStreaming.current = isStreaming;
    return undefined;
  }, [isStreaming]);

  useEffect(() => {
    if (owner === 'voice') return;
    if (apiReachable === false) setLive('offline');
    else if (isStreaming) setLive(streamingState(toolCalls ?? []));
    else if (justDone) setLive('done');
    else if (pending > 0) setLive('approval');
    else setLive('idle');
  }, [isStreaming, toolCalls, apiReachable, justDone, pending, setLive, owner]);

  if (hosted === 'checking') return <LoadingScreen />;
  if (hosted === 'signed-out') return <SignInScreen />;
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
          <Outlet key={generation} />
        </main>
      </div>
    </div>
  );
}
