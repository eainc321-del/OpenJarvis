// jarvis-os: the only screen a hosted ALFRED shows before sign-in.
import { LogIn } from 'lucide-react';
import { Frame } from '../personal/Onboarding';
import { loginUrl, useHosted } from './session';

export function SignInScreen() {
  const provider = useHosted((s) => s.provider);
  const refused = new URLSearchParams(window.location.search).get('signin_error');
  const error = useHosted((s) => s.error) || refused || '';
  return (
    <Frame>
      <div className="text-center">
        <h1 className="text-[24px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>Sign in to ALFRED</h1>
        <p className="mt-2 text-[15px]" style={{ color: 'var(--color-text-secondary)' }}>
          This is a shared ALFRED. Only people the owner added can get in, and each sees only their own workspaces.
        </p>
        {error && <p className="mt-3 text-[14px]" style={{ color: 'var(--color-error)' }}>{error}</p>}
        <a className="jos-btn jos-btn-primary mt-6 inline-flex" href={loginUrl(refused ? '/' : window.location.pathname)}>
          <LogIn size={16} /> Sign in with {provider || 'your account'}
        </a>
      </div>
    </Frame>
  );
}
