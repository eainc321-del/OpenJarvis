// jarvis-os: the frame every page shares (label, title, intro, width).
import type { ReactNode } from 'react';

export function Page({ label, title, intro, actions, children, wide = false }: {
  label: string;
  title: ReactNode;
  intro?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    <div className="flex-1 overflow-y-auto">
      <div className={`mx-auto ${wide ? 'max-w-[1240px]' : 'max-w-[1000px]'} px-6 lg:px-10 py-8`}>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0">
            <div className="jos-label">{label}</div>
            <h1 className="mt-2 text-[28px] font-semibold tracking-tight" style={{ color: 'var(--color-text)' }}>{title}</h1>
            {intro && <p className="mt-1.5 text-[15px] max-w-[680px]" style={{ color: 'var(--color-text-secondary)' }}>{intro}</p>}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </div>
        {children}
      </div>
    </div>
  );
}

export function Panel({ title, aside, children, className = '' }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`jos-panel p-5 ${className}`}>
      {(title || aside) && (
        <div className="flex items-center justify-between gap-3 mb-3">
          {title && <h2 className="text-[15px] font-semibold" style={{ color: 'var(--color-text)' }}>{title}</h2>}
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-3 text-[14px]" style={{ color: 'var(--color-text-tertiary)' }}>{children}</p>;
}

export function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}
