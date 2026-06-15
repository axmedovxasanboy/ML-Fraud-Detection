export function Empty({ icon: Icon, title, hint }) {
  return (
    <div className="flex flex-col items-center justify-center py-14 text-center">
      {Icon && (
        <div className="mb-3 rounded-xl border border-line bg-surface-sunken p-3 text-ink-muted">
          <Icon size={20} />
        </div>
      )}
      <p className="text-sm font-medium text-ink">{title}</p>
      {hint && <p className="text-xs text-ink-muted mt-1">{hint}</p>}
    </div>
  );
}

export function ErrorBox({ error }) {
  const msg = error?.message || String(error);
  return (
    <div className="rounded-xl border border-bad/30 bg-bad-soft p-4 text-sm text-bad">
      {msg}
    </div>
  );
}

export function Skeleton({ className = "" }) {
  return (
    <div className={`animate-pulse rounded-md bg-surface-sunken ${className}`} />
  );
}
