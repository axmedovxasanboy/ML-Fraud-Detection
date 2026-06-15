import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Users as UsersIcon, CreditCard, Store, Receipt,
  ShieldCheck, ShieldAlert, RefreshCw, Loader2,
} from "lucide-react";

import { api } from "../api/client.js";
import { fmtNum } from "../lib/format.js";
import { Card, CardBody, CardHeader } from "../components/Card.jsx";
import { ErrorBox, Skeleton } from "../components/Empty.jsx";
import JobsPanel from "../components/JobsPanel.jsx";

const STAGE_LABEL = {
  entities:   "Generating entities",
  legitimate: "Running legitimate simulation",
  fraud:      "Injecting fraud scenarios",
  loading:    "Writing to PostgreSQL",
  done:       "Done",
};

export default function Dashboard() {
  const qc = useQueryClient();
  const { data, isLoading, error, isFetching, refetch } = useQuery({
    queryKey: ["stats"],
    queryFn: () => api.stats(),
  });

  // Surfaced from the jobs cache (no extra polling) so we can banner-up
  // when generation is actively running.
  const jobsQ = useQuery({
    queryKey: ["generate", "jobs"],
    queryFn: () => api.jobs(),
  });
  const activeJob = (jobsQ.data || []).find(
    (j) => j.status === "running" || j.status === "pending",
  );

  if (error) return <ErrorBox error={error} />;
  if (isLoading || !data) return <DashboardSkeleton />;

  const maxScenario = Math.max(1, ...(data.by_scenario || []).map((x) => x.count));
  const maxChannel  = Math.max(1, ...(data.by_channel  || []).map((x) => x.count));

  return (
    <div className="space-y-6">
      {activeJob && (
        <div className="card !shadow-soft p-4 border-accent/40">
          <div className="flex items-center gap-3">
            <Loader2 size={18} className="text-accent animate-spin shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-ink">
                Generation in progress
                <span className="ml-2 font-mono text-xs text-ink-muted">
                  {activeJob.job_id.slice(0, 8)}…
                </span>
              </p>
              <p className="text-xs text-ink-muted mt-0.5">
                Stage: <span className="text-ink">{STAGE_LABEL[activeJob.stage] || "queued"}</span>
                {" · "}rows will appear once the commit finishes.
              </p>
            </div>
          </div>
          {activeJob.progress?.total > 0 && (
            <div className="mt-3">
              <div className="flex items-center justify-between text-[11px] text-ink-muted mb-1">
                <span>{STAGE_LABEL[activeJob.stage]}</span>
                <span className="font-mono tabular-nums">
                  {fmtNum(activeJob.progress.current)} / {fmtNum(activeJob.progress.total)} ·{" "}
                  {Math.min(100, Math.round((activeJob.progress.current / activeJob.progress.total) * 100))}%
                </span>
              </div>
              <div className="h-1.5 rounded-full bg-surface-sunken overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-indigo-500 to-indigo-400 transition-[width] duration-500"
                  style={{
                    width: `${Math.min(100, (activeJob.progress.current / activeJob.progress.total) * 100)}%`,
                  }}
                />
              </div>
            </div>
          )}
        </div>
      )}

      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-ink">Overview</h2>
          <p className="text-xs text-ink-muted mt-0.5">
            Snapshot of what's currently in the <span className="font-mono">transactions</span> database.
          </p>
        </div>
        <button
          className="btn-ghost"
          onClick={() => {
            refetch();
            qc.invalidateQueries({ queryKey: ["generate", "jobs"] });
          }}
        >
          <RefreshCw size={14} className={isFetching ? "animate-spin" : ""} />
          Refresh
        </button>
      </div>

      {/* KPI grid */}
      <section className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <Stat icon={UsersIcon}   label="Users"        value={fmtNum(data.users)} />
        <Stat icon={CreditCard}  label="Cards"        value={fmtNum(data.cards)} />
        <Stat icon={Store}       label="Merchants"    value={fmtNum(data.merchants)} />
        <Stat icon={Receipt}     label="Transactions" value={fmtNum(data.transactions)} />
        <Stat icon={ShieldCheck} label="Legitimate"   value={fmtNum(data.legitimate_transactions)}
              footer={`${(100 - data.fraud_rate_pct).toFixed(2)}%`} tone="good" />
        <Stat icon={ShieldAlert} label="Fraud"        value={fmtNum(data.fraud_transactions)}
              footer={`${data.fraud_rate_pct.toFixed(2)}%`} tone="bad" />
      </section>

      <section className="grid lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 grid md:grid-cols-2 gap-4">
          <BarChartCard
            title="Fraud transactions by scenario"
            rows={data.by_scenario}
            getLabel={(r) => r.fraud_scenario}
            getCount={(r) => r.count}
            max={maxScenario}
            tone="fraud"
          />
          <BarChartCard
            title="Transactions by channel"
            rows={data.by_channel}
            getLabel={(r) => r.channel || "unknown"}
            getCount={(r) => r.count}
            max={maxChannel}
          />
        </div>

        <Card>
          <CardHeader title="Recent generation jobs"
                      subtitle="Auto-refreshes; new rows appear in the database when a job completes." />
          <CardBody className="!pt-3">
            <JobsPanel />
          </CardBody>
        </Card>
      </section>
    </div>
  );
}

function Stat({ icon: Icon, label, value, footer, tone = "neutral" }) {
  const tones = {
    neutral: "text-ink",
    good:    "text-good",
    bad:     "text-bad",
  };
  const ringTones = {
    neutral: "bg-accent-soft text-accent",
    good:    "bg-good-soft text-good",
    bad:     "bg-bad-soft text-bad",
  };
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="label">{label}</p>
          <p className={`mt-1.5 text-2xl font-semibold tracking-tight ${tones[tone]}`}>
            {value}
          </p>
          {footer && <p className="mt-0.5 text-xs text-ink-muted">{footer}</p>}
        </div>
        <span className={`shrink-0 inline-flex h-8 w-8 items-center justify-center rounded-lg ${ringTones[tone]}`}>
          <Icon size={16} />
        </span>
      </div>
    </Card>
  );
}

function BarChartCard({ title, rows, getLabel, getCount, max, tone }) {
  return (
    <Card>
      <CardHeader title={title} />
      <CardBody>
        {(!rows || rows.length === 0) && (
          <p className="text-sm text-ink-muted">No data yet.</p>
        )}
        <div className="space-y-2">
          {rows?.map((r, i) => {
            const pct = (getCount(r) / max) * 100;
            const fill = tone === "fraud"
              ? "bg-gradient-to-r from-rose-400 to-rose-300"
              : "bg-gradient-to-r from-indigo-500 to-indigo-300";
            return (
              <div key={i} className="grid grid-cols-[180px_1fr_auto] items-center gap-3">
                <span className="text-xs text-ink-muted truncate">{getLabel(r)}</span>
                <div className="h-2 rounded-full bg-surface-sunken overflow-hidden">
                  <div className={`h-full ${fill}`} style={{ width: `${pct}%` }} />
                </div>
                <span className="font-mono text-xs text-ink tabular-nums">
                  {fmtNum(getCount(r))}
                </span>
              </div>
            );
          })}
        </div>
      </CardBody>
    </Card>
  );
}

function DashboardSkeleton() {
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-6 gap-3">
        {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-24" />)}
      </div>
      <div className="grid lg:grid-cols-3 gap-4">
        <Skeleton className="h-72 lg:col-span-2" />
        <Skeleton className="h-72" />
      </div>
    </div>
  );
}
