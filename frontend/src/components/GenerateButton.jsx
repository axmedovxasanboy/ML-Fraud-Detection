import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles, Play, Loader2, AlertTriangle, RefreshCw } from "lucide-react";

import Modal from "./Modal.jsx";
import { api } from "../api/client.js";
import { fmtNum } from "../lib/format.js";
import { useToast } from "./Toast.jsx";
import JobsPanel from "./JobsPanel.jsx";

export default function GenerateButton() {
  const [open, setOpen] = useState(false);
  const [pinSeed, setPinSeed] = useState(false);
  const [seed, setSeed] = useState("42");

  const qc = useQueryClient();
  const toast = useToast();

  // Fetch the configuration snapshot only when the modal is open.
  const settingsQ = useQuery({
    queryKey: ["settings", "summary"],
    queryFn: () => api.settings(),
    enabled: open,
  });

  // Derive "busy" from the jobs list (already kept fresh by JobsPanel) —
  // we don't separately poll /api/generate/status.
  const jobsQ = useQuery({
    queryKey: ["generate", "jobs"],
    queryFn: () => api.jobs(),
  });
  const busy = (jobsQ.data || []).some(
    (j) => j.status === "running" || j.status === "pending",
  );

  const summary = useMemo(() => {
    const items = settingsQ.data || [];
    const get = (key) => items.find((c) => c.key === key)?.value;
    const fc = get("fraud_counts") || {};
    const totalFraud = Object.values(fc).reduce((a, b) => a + Number(b || 0), 0);
    return {
      num_users:      get("num_users"),
      num_merchants:  get("num_merchants"),
      cards_per_user: get("cards_per_user"),
      sim_start_date: get("sim_start_date"),
      sim_end_date:   get("sim_end_date"),
      fraud_total:    totalFraud,
      fraud_counts:   fc,
    };
  }, [settingsQ.data]);

  const startMut = useMutation({
    mutationFn: (body) => api.generate(body),
    onSuccess: (job) => {
      toast.push({
        kind: "info",
        title: "Generation started",
        description: `Job ${job.job_id.slice(0, 8)}… · this can take a few minutes.`,
      });
      // Pulling the new pending/running job into the cache makes
      // JobsPanel start its conditional polling immediately.
      qc.invalidateQueries({ queryKey: ["generate"] });
      setOpen(false);
    },
    onError: (err) => {
      toast.push({ kind: "error", title: "Failed to start", description: err.message });
    },
  });

  return (
    <>
      <button
        className="btn-primary"
        onClick={() => setOpen(true)}
        disabled={busy}
        title={busy ? "Generation already running" : "Generate more synthetic data"}
      >
        {busy ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />}
        {busy ? "Generating…" : "Generate data"}
      </button>

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Generate synthetic data"
        subtitle="Run the pipeline against the live database using the saved configuration"
        size="lg"
        footer={
          <>
            <button className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button>
            <button
              className="btn-primary"
              disabled={startMut.isPending || busy}
              onClick={() =>
                startMut.mutate(pinSeed ? { seed: Number(seed) || 0 } : {})
              }
            >
              {startMut.isPending
                ? (<><Loader2 size={14} className="animate-spin" /> Starting…</>)
                : (<><Play size={14} /> Start generation</>)}
            </button>
          </>
        }
      >
        <div className="space-y-5">
          <div className="rounded-lg border border-warn/30 bg-warn-soft p-3 text-xs text-warn flex gap-2">
            <AlertTriangle size={16} className="shrink-0 mt-0.5" />
            <div className="leading-relaxed">
              The pipeline appends new rows to your <span className="font-semibold">transactions</span> database.
              Existing rows are preserved (<span className="font-mono">ON CONFLICT DO NOTHING</span>).
              A 12-month window with 2,000 users typically takes about 3 minutes.
            </div>
          </div>

          <div>
            <p className="label mb-2">Configuration snapshot</p>
            <div className="grid grid-cols-3 gap-3">
              <SnapStat label="Users"     value={fmtNum(summary.num_users)} />
              <SnapStat label="Merchants" value={fmtNum(summary.num_merchants)} />
              <SnapStat label="Cards/user" value={
                Array.isArray(summary.cards_per_user)
                  ? `${summary.cards_per_user[0]}–${summary.cards_per_user[1]}`
                  : "—"
              } />
              <SnapStat label="Window start" value={summary.sim_start_date || "—"} mono />
              <SnapStat label="Window end"   value={summary.sim_end_date   || "—"} mono />
              <SnapStat label="Fraud incidents (sum)" value={fmtNum(summary.fraud_total)} />
            </div>
          </div>

          <div>
            <p className="label mb-2">Fraud incidents per scenario</p>
            <div className="grid grid-cols-2 gap-1.5 text-xs">
              {Object.entries(summary.fraud_counts || {}).map(([k, v]) => (
                <div
                  key={k}
                  className="flex justify-between rounded-md border border-line bg-surface-soft px-2.5 py-1.5"
                >
                  <span className="font-mono text-ink-muted">{k}</span>
                  <span className="font-semibold text-ink">{fmtNum(v)}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-line bg-surface-soft p-3">
            <label className="flex items-start gap-2.5 text-xs text-ink-muted leading-relaxed cursor-pointer">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={pinSeed}
                onChange={(e) => setPinSeed(e.target.checked)}
              />
              <span>
                Pin the RNG seed to a specific value for reproducibility.
                <span className="block text-ink-muted/80">
                  Leave unchecked (default) so each run uses fresh entropy — repeating a
                  seed produces identical UUIDs and the database <span className="font-mono">ON CONFLICT</span>{" "}
                  clause will silently drop every row.
                </span>
              </span>
            </label>
            {pinSeed && (
              <div className="mt-3 flex items-center gap-2">
                <input
                  type="number"
                  className="input !w-40"
                  value={seed}
                  onChange={(e) => setSeed(e.target.value)}
                />
                <button
                  type="button"
                  className="btn-ghost !px-2 !py-1.5"
                  onClick={() => setSeed(String(Math.floor(Math.random() * 1_000_000)))}
                  title="Random seed"
                >
                  <RefreshCw size={14} />
                </button>
              </div>
            )}
          </div>

          <div>
            <p className="label mb-2">Recent jobs</p>
            <JobsPanel compact />
          </div>
        </div>
      </Modal>
    </>
  );
}

function SnapStat({ label, value, mono }) {
  return (
    <div className="rounded-lg border border-line bg-surface-soft px-3 py-2">
      <p className="text-[10px] uppercase tracking-wider text-ink-muted">{label}</p>
      <p className={`text-sm font-semibold text-ink mt-0.5 ${mono ? "font-mono" : ""}`}>
        {value ?? "—"}
      </p>
    </div>
  );
}
