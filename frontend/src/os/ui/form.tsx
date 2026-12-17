// jarvis-os: form rows and controls shared by the settings pages.
import type { ReactNode } from 'react';

export function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="grid gap-2 sm:grid-cols-[260px_1fr] sm:gap-8 py-4" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
      <div>
        <div className="text-[15px]" style={{ color: 'var(--color-text)' }}>{label}</div>
        {hint && <div className="text-[13px] mt-1" style={{ color: 'var(--color-text-tertiary)' }}>{hint}</div>}
      </div>
      <div className="max-w-[440px]">{children}</div>
    </div>
  );
}

export function Segmented<T extends string>({ value, options, onChange, disabled }: {
  value: T;
  options: { id: T; label: string }[];
  onChange: (v: T) => void;
  disabled?: boolean;
}) {
  return (
    <div className="inline-flex p-1 rounded-xl gap-1" style={{ border: '1px solid var(--color-border)', background: 'var(--color-input-bg)' }}>
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          disabled={disabled}
          aria-pressed={value === o.id}
          onClick={() => onChange(o.id)}
          className="h-8 px-3.5 rounded-lg text-[14px] cursor-pointer disabled:cursor-default"
          style={{
            background: value === o.id ? 'rgba(128,220,232,0.12)' : 'transparent',
            color: value === o.id ? 'var(--color-text)' : 'var(--color-text-secondary)',
          }}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ checked, onChange, disabled, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="relative w-11 h-6 rounded-full cursor-pointer transition-colors disabled:cursor-default"
      style={{ background: checked ? 'var(--color-accent)' : 'rgba(128,220,232,0.12)' }}
    >
      <span
        className="absolute top-0.5 w-5 h-5 rounded-full transition-all"
        style={{ left: checked ? 22 : 2, background: checked ? 'var(--color-on-accent)' : 'var(--color-text-secondary)' }}
      />
    </button>
  );
}
