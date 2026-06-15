import { useQuery } from "@tanstack/react-query";
import { Database, Key, Link2, RefreshCw } from "lucide-react";

import { api } from "../api/client.js";
import { fmtNum } from "../lib/format.js";
import { Card, CardBody, CardHeader } from "../components/Card.jsx";
import { ErrorBox, Skeleton } from "../components/Empty.jsx";
import Badge from "../components/Badge.jsx";

export default function Schema() {
  const schemaQ = useQuery({
    queryKey: ["schema"],
    queryFn: () => api.schema(),
    staleTime: 60_000,
  });

  // Counts loaded separately (COUNT(*) on transactions can take a few seconds)
  const countsQ = useQuery({
    queryKey: ["schema", "counts"],
    queryFn: () => api.schemaCounts(),
    staleTime: 30_000,
  });

  if (schemaQ.error) return <ErrorBox error={schemaQ.error} />;
  if (schemaQ.isLoading || !schemaQ.data) return <SchemaSkeleton />;

  const tables = schemaQ.data.tables;
  const counts = countsQ.data?.counts || {};

  // For the relationships summary: collect all FK edges
  const edges = [];
  for (const t of tables) {
    for (const c of t.columns) {
      if (c.fk_table) {
        edges.push({ from: t.name, fromCol: c.name, to: c.fk_table, toCol: c.fk_column });
      }
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-ink">Database schema</h2>
          <p className="text-xs text-ink-muted mt-0.5">
            Tables in the <span className="font-mono">transactions</span> database, their columns, and how they relate.
          </p>
        </div>
        <button
          className="btn-ghost"
          onClick={() => { schemaQ.refetch(); countsQ.refetch(); }}
        >
          <RefreshCw size={14} className={countsQ.isFetching ? "animate-spin" : ""} />
          Refresh
        </button>
      </div>

      <RelationshipsCard edges={edges} />

      <section className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
        {tables.map((t) => (
          <TableCard
            key={t.name}
            table={t}
            rowCount={counts[t.name]}
            countsLoading={countsQ.isLoading}
            onJump={(target) => {
              const el = document.getElementById(`table-${target}`);
              if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
            }}
          />
        ))}
      </section>
    </div>
  );
}

function RelationshipsCard({ edges }) {
  if (!edges.length) return null;
  return (
    <Card>
      <CardHeader title="Relationships" subtitle={`${edges.length} foreign-key reference${edges.length === 1 ? "" : "s"}`} />
      <CardBody className="!pt-3">
        <ul className="grid sm:grid-cols-2 gap-y-1 gap-x-4">
          {edges.map((e, i) => (
            <li key={i} className="flex items-center gap-2 text-xs text-ink-muted font-mono">
              <span className="text-ink">{e.from}</span>
              <span className="text-ink-muted">.{e.fromCol}</span>
              <Link2 size={12} className="text-accent shrink-0" />
              <span className="text-ink">{e.to}</span>
              <span className="text-ink-muted">.{e.toCol}</span>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}

function TableCard({ table, rowCount, countsLoading, onJump }) {
  return (
    <Card className="overflow-hidden">
      <div id={`table-${table.name}`} />
      <div className="flex items-center justify-between px-5 py-4 border-b border-line bg-surface-sunken/50">
        <div className="flex items-center gap-2 min-w-0">
          <Database size={14} className="text-accent shrink-0" />
          <h3 className="text-sm font-semibold text-ink font-mono truncate">{table.name}</h3>
        </div>
        <div className="shrink-0">
          {rowCount != null ? (
            <Badge mono>{fmtNum(rowCount)} rows</Badge>
          ) : countsLoading ? (
            <Skeleton className="h-5 w-20" />
          ) : (
            <Badge variant="warn" mono>n/a</Badge>
          )}
        </div>
      </div>

      <div className="p-3">
        <ul className="divide-y divide-line">
          {table.columns.map((c) => (
            <li key={c.name} className="grid grid-cols-[auto_1fr_auto] items-center gap-2 px-2 py-1.5">
              <span className="shrink-0 flex items-center gap-1">
                {c.is_pk && (
                  <span title="Primary key" className="inline-flex items-center justify-center w-5 h-5 rounded bg-warn-soft text-warn">
                    <Key size={10} />
                  </span>
                )}
                {c.fk_table && (
                  <button
                    onClick={() => onJump(c.fk_table)}
                    title={`Foreign key → ${c.fk_table}.${c.fk_column}`}
                    className="inline-flex items-center justify-center w-5 h-5 rounded bg-accent-soft text-accent hover:bg-accent hover:text-white transition-colors"
                  >
                    <Link2 size={10} />
                  </button>
                )}
              </span>
              <span className="font-mono text-xs text-ink truncate">{c.name}</span>
              <span className="font-mono text-[11px] text-ink-muted text-right">
                {c.type}{!c.nullable && <span className="ml-1 text-bad">*</span>}
                {c.fk_table && (
                  <button
                    onClick={() => onJump(c.fk_table)}
                    className="ml-2 text-accent hover:underline"
                  >
                    → {c.fk_table}
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

function SchemaSkeleton() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-20" />
      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
        {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-72" />)}
      </div>
    </div>
  );
}
