import { ChevronLeft, ChevronRight } from "lucide-react";
import { fmtNum } from "../lib/format.js";

export default function Pagination({ total, limit, offset, onChange, onLimit }) {
  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + limit, total);
  const canPrev = offset > 0;
  const canNext = end < total;

  return (
    <div className="flex items-center justify-between gap-3 border-t border-line bg-surface-soft px-4 py-3">
      <p className="text-xs text-ink-muted">
        {total === 0
          ? "0 rows"
          : `${fmtNum(start)}–${fmtNum(end)} of ${fmtNum(total)}`}
      </p>
      <div className="flex items-center gap-2">
        {onLimit && (
          <select
            value={limit}
            onChange={(e) => onLimit(+e.target.value)}
            className="input !w-auto !py-1 text-xs"
          >
            {[25, 50, 100, 200, 500].map((n) => (
              <option key={n} value={n}>
                {n} / page
              </option>
            ))}
          </select>
        )}
        <button
          className="btn-ghost !px-2 !py-1.5"
          disabled={!canPrev}
          onClick={() => onChange(Math.max(0, offset - limit))}
        >
          <ChevronLeft size={14} />
        </button>
        <button
          className="btn-ghost !px-2 !py-1.5"
          disabled={!canNext}
          onClick={() => onChange(offset + limit)}
        >
          <ChevronRight size={14} />
        </button>
      </div>
    </div>
  );
}
