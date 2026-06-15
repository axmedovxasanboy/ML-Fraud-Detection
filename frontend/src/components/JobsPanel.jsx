import { useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Loader2, CheckCircle2, AlertTriangle, Clock, AlertCircle,
} from "lucide-react";

import { api } from "../api/client.js";
import { fmtNum } from "../lib/format.js";
import Badge from "./Badge.jsx";
import { Empty } from "./Empty.jsx";
import { useToast } from "./Toast.jsx";

const STAGE_LABEL = {
  entities:   "Generating entities",
  legitimate: "Running legitimate simulation",
  fraud:      "Injecting fraud scenarios",
  loading:    "Writing to PostgreSQL",
  done:       "Done",
};

export default function JobsPanel({ compact = false }) {
  const qc = useQueryClient();
  const toast = useToast();

  // Poll only while there's an active job; stop the moment everything is idle.
  // The interval is set from the previous fetch's data, so the first request
  // happens on mount (no polling), and subsequent requests happen only as
  // long as a job remains in flight.
  const { data: jobs, isLoading } = useQuery({
    queryKey: ["generate", "jobs"],
    queryFn: () => api.jobs(),
    refetchInterval: (q) => {
      const data = q.state.data;
      const active = data?.some((j) => j.status === "running" || j.status === "pending");
      return active ? 2500 : false;
    },
  });

  // When a job transitions to completed/failed since the previous fetch,
  // invalidate everything that's derived from the database and toast the
  // *real* row counts (attempted vs actually inserted).
  const prevStatuses = useRef(new Map());
  useEffect(() => {
    if (!jobs) return;
    const seen = prevStatuses.current;

    for (const j of jobs) {
      const prev = seen.get(j.job_id);
      if (prev !== j.status) {
        if (prev && (j.status === "completed" || j.status === "failed")) {
          // Refresh DB-derived data once the job finishes.
          qc.invalidateQueries({ queryKey: ["stats"] });
          qc.invalidateQueries({ queryKey: ["transactions"] });
          qc.invalidateQueries({ queryKey: ["users"] });
          qc.invalidateQueries({ queryKey: ["cards"] });
          qc.invalidateQueries({ queryKey: ["merchants"] });

          if (j.status === "completed") {
            const ins = j.insertion?.inserted;
            const att = j.insertion?.attempted;
            const allCollided =
              ins && Object.values(ins).every((v) => v === 0) &&
              att && Object.values(att).some((v) => v > 0);
            if (allCollided) {
              toast.push({
                kind: "error",
                title: "No new rows were inserted",
                description:
                  "Every generated row collided with an existing primary key (likely a re-used RNG seed). " +
                  "Run again with a fresh seed.",
                ttl: 9000,
              });
            } else if (ins) {
              toast.push({
                kind: "success",
                title: "Generation complete",
                description: `+${fmtNum(ins.transactions)} transactions, +${fmtNum(ins.users)} users, +${fmtNum(ins.cards)} cards inserted`,
              });
            }
          } else if (j.status === "failed") {
            toast.push({
              kind: "error",
              title: "Generation failed",
              description: j.error || "see uvicorn logs",
              ttl: 9000,
            });
          }
        }
        seen.set(j.job_id, j.status);
      }
    }
  }, [jobs, qc, toast]);

  if (isLoading) {
    return <div className="text-xs text-ink-muted">Loading jobs…</div>;
  }
  if (!jobs || jobs.length === 0) {
    return (
      <div className={`card ${compact ? "" : "p-4"}`}>
        <Empty
          icon={Clock}
          title="No generation jobs yet"
          hint="Click “Generate data” to start your first run."
        />
      </div>
    );
  }
  const list = compact ? jobs.slice(0, 3) : jobs;

  return (
    <div className="space-y-2">
      {list.map((j) => (
        <JobRow key={j.job_id} job={j} />
      ))}
    </div>
  );
}

function JobRow({ job }) {
  const { Icon, color, label } = stateBadge(job.status);
  const ins = job.insertion?.inserted;
  const att = job.insertion?.attempted;
  const allCollided =
    ins && Object.values(ins).every((v) => v === 0) &&
    att && Object.values(att).some((v) => v > 0);

  return (
    <div className="card p-3">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <Icon size={16} className={color} />
          <p className="text-xs font-mono truncate text-ink-muted">
            {job.job_id.slice(0, 8)}
          </p>
          <Badge variant={badgeVariant(job.status)}>{label}</Badge>
          {job.status === "running" && (
            <span className="text-xs text-ink-muted">
              · {STAGE_LABEL[job.stage] || job.stage}
            </span>
          )}
        </div>
        <p className="text-[11px] text-ink-muted">{fmtTime(job.queued_at)}</p>
      </div>

      {job.status === "running" && job.progress?.total > 0 && (
        <ProgressBar
          current={job.progress.current}
          total={job.progress.total}
          label={STAGE_LABEL[job.stage]}
        />
      )}

      {ins && att && (
        <div className="mt-2 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
          <Counter label="users"     attempted={att.users}        inserted={ins.users} />
          <Counter label="cards"     attempted={att.cards}        inserted={ins.cards} />
          <Counter label="merchants" attempted={att.merchants}    inserted={ins.merchants} />
          <Counter label="tx"        attempted={att.transactions} inserted={ins.transactions} />
        </div>
      )}

      {allCollided && (
        <div className="mt-2 flex items-start gap-2 rounded-md bg-warn-soft border border-warn/30 px-2.5 py-2 text-xs text-warn">
          <AlertCircle size={14} className="shrink-0 mt-0.5" />
          <span>
            Every generated row collided with an existing primary key —
            nothing was added. This usually means the same RNG seed was used
            twice. Run again without pinning the seed.
          </span>
        </div>
      )}
      {job.error && (
        <p className="mt-2 text-xs text-bad break-words">{job.error}</p>
      )}
    </div>
  );
}

function ProgressBar({ current, total, label }) {
  const pct = total > 0 ? Math.min(100, Math.round((current / total) * 100)) : 0;
  return (
    <div className="mt-2">
      <div className="flex items-center justify-between text-[11px] text-ink-muted mb-1">
        <span>{label}</span>
        <span className="font-mono tabular-nums">
          {fmtNum(current)} / {fmtNum(total)} · {pct}%
        </span>
      </div>
      <div className="h-1.5 rounded-full bg-surface-sunken overflow-hidden">
        <div
          className="h-full bg-gradient-to-r from-indigo-500 to-indigo-400 transition-[width] duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function Counter({ label, attempted, inserted }) {
  const skipped = attempted - inserted;
  const colour =
    inserted === 0 && attempted > 0 ? "text-warn" :
    skipped > 0                     ? "text-ink"  : "text-good";
  return (
    <div className="rounded-md bg-surface-soft border border-line px-2 py-1.5">
      <p className="text-[10px] uppercase tracking-wider text-ink-muted">{label}</p>
      <p className={`text-sm font-semibold tabular-nums ${colour}`}>
        +{fmtNum(inserted)}
      </p>
      {skipped > 0 && (
        <p className="text-[10px] text-ink-muted">
          {fmtNum(skipped)} skipped
        </p>
      )}
    </div>
  );
}

function stateBadge(status) {
  switch (status) {
    case "running":   return { Icon: Loader2,        color: "text-accent animate-spin", label: "running" };
    case "completed": return { Icon: CheckCircle2,   color: "text-good",                label: "completed" };
    case "failed":    return { Icon: AlertTriangle,  color: "text-bad",                 label: "failed" };
    default:          return { Icon: Clock,          color: "text-ink-muted",           label: status };
  }
}
function badgeVariant(s) {
  if (s === "running")   return "accent";
  if (s === "completed") return "legit";
  if (s === "failed")    return "fraud";
  return "neutral";
}
function fmtTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString();
}
