const VARIANTS = {
  neutral: "bg-surface-sunken text-ink-muted border-line",
  fraud:   "bg-bad-soft text-bad border-bad/30",
  legit:   "bg-good-soft text-good border-good/30",
  accent:  "bg-accent-soft text-accent border-accent/25",
  warn:    "bg-warn-soft text-warn border-warn/25",
  uzcard:  "bg-blue-50 text-blue-700 border-blue-200",
  humo:    "bg-fuchsia-50 text-fuchsia-700 border-fuchsia-200",
};

export default function Badge({ children, variant = "neutral", className = "", mono = false }) {
  const cls = VARIANTS[variant] || VARIANTS.neutral;
  return (
    <span
      className={[
        "inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5",
        "text-[11px] font-medium leading-4",
        mono ? "font-mono" : "",
        cls,
        className,
      ].join(" ")}
    >
      {children}
    </span>
  );
}
