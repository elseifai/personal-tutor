import type { ReactNode } from "react";

export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? "–" : `${value}%`;
}

export function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3">
      <div className="text-xs text-[var(--muted-foreground)]">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-[var(--foreground)]">
        {value}
      </div>
      {hint && <div className="mt-0.5 text-xs text-[var(--muted-foreground)]">{hint}</div>}
    </div>
  );
}

export function Bar({ value }: { value: number }) {
  return (
    <div className="h-2 w-full rounded-full bg-[var(--muted)]">
      <div
        className="h-2 rounded-full bg-[var(--primary)]"
        style={{ width: `${Math.max(0, Math.min(100, value))}%` }}
      />
    </div>
  );
}

export function Card({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-medium text-[var(--foreground)]">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-[var(--muted-foreground)]">{children}</p>;
}
