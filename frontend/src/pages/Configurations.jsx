import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Calendar, Users as UsersIcon, ShieldAlert, Coffee, Globe2, Database,
  RotateCcw, Save, RefreshCw,
} from "lucide-react";

import { api } from "../api/client.js";
import { Card, CardBody, CardHeader } from "../components/Card.jsx";
import { ErrorBox, Skeleton } from "../components/Empty.jsx";
import { useToast } from "../components/Toast.jsx";

/* ──────────────────────────────────────────────────────────────────
   Section layout — every key in the configurations table belongs
   to exactly one section. Anything not listed falls into "other".
   ────────────────────────────────────────────────────────────────── */
const SECTIONS = [
  {
    id: "window", title: "Simulation window", icon: Calendar,
    description: "When the synthetic timeline starts and ends, plus the RNG seed.",
    keys: ["random_seed", "sim_start_date", "sim_end_date", "march_8_year"],
  },
  {
    id: "population", title: "Population", icon: UsersIcon,
    description: "How many entities the generator should produce.",
    keys: ["num_users", "num_merchants", "cards_per_user"],
  },
  {
    id: "fraud_counts", title: "Fraud incidents", icon: ShieldAlert,
    description: "Number of incidents per fraud scenario per generation run.",
    keys: ["fraud_counts"],
  },
  {
    id: "legit", title: "Legitimate behaviour", icon: Coffee,
    description: "Probabilities and amounts driving everyday spending patterns.",
    keys: [
      "breakfast_prob", "breakfast_mean_uzs", "breakfast_std_uzs",
      "lunch_prob", "lunch_min_uzs", "lunch_max_uzs",
      "family_burst_amount", "family_burst_mcc",
      "rural_balance_trigger", "rural_atm_min", "rural_atm_max",
      "rural_blackout_min_h", "rural_blackout_max_h", "rural_trigger_prob",
      "income_buckets",
    ],
  },
  {
    id: "scenarios", title: "Fraud-scenario tuning", icon: ShieldAlert,
    description: "Per-scenario knobs (windows, ratios, probe amounts).",
    keys: [
      "smurfing_mule_count_range", "smurfing_amount_range",
      "smurfing_target_income", "smurfing_window_hours",
      "microloan_amounts", "microloan_cashout_seconds",
      "social_eng_drain_ratio_range", "social_eng_max_seconds",
      "remote_access_hour_range", "remote_access_session_max",
      "holiday_shell_burst_count", "holiday_shell_burst_hours",
      "chain_a_to_b_minutes", "chain_b_to_c_minutes",
      "salami_fail_amounts", "salami_success_range",
      "ato_probe_count_range", "ato_probe_amounts",
      "telegram_scam_descriptions",
    ],
  },
  {
    id: "reference", title: "Reference data", icon: Globe2,
    description: "Geography, MCC codes, merchant pools — rarely changed.",
    keys: [
      "uzbekistan_regions", "bank_mfos", "loan_mfo_codes",
      "card_prefixes", "monthly_income_limit",
      "mcc_codes", "merchant_names_by_mcc",
      "channels", "common_descriptions", "output_dir",
    ],
  },
  {
    id: "database", title: "Database", icon: Database,
    description: "Persistence and bulk-load tuning.",
    keys: ["transaction_insert_chunk_size"],
  },
];

/* ──────────────────────────────────────────────────────────────────
   Page
   ────────────────────────────────────────────────────────────────── */
export default function Configurations() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["settings"], queryFn: () => api.settings(),
  });

  const reseedMut = useMutation({
    mutationFn: () => api.reseed(),
    onSuccess: (r) => {
      toast.push({ kind: "success", title: "Re-seeded defaults", description: `Inserted ${r.inserted} rows` });
      qc.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (e) => toast.push({ kind: "error", title: "Re-seed failed", description: e.message }),
  });

  if (error) return <ErrorBox error={error} />;
  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-72" />)}
      </div>
    );
  }

  const byKey = Object.fromEntries(data.map((c) => [c.key, c]));

  return (
    <div className="space-y-6">
      <div className="card p-4 flex items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-ink">Generation parameters</h2>
          <p className="text-xs text-ink-muted mt-0.5 max-w-2xl">
            These values are persisted in the <span className="font-mono">configurations</span> table and
            used the next time you click <span className="font-semibold">Generate data</span>.
            Changes save to PostgreSQL immediately. Defaults can always be restored from
            project <span className="font-mono">config.py</span>.
          </p>
        </div>
        <button
          className="btn-ghost shrink-0"
          onClick={() => reseedMut.mutate()}
          disabled={reseedMut.isPending}
        >
          <RotateCcw size={14} />
          Re-seed missing defaults
        </button>
      </div>

      {SECTIONS.map((section) => {
        const items = section.keys.map((k) => byKey[k]).filter(Boolean);
        if (items.length === 0) return null;
        const Icon = section.icon;
        return (
          <Card key={section.id}>
            <CardHeader
              title={
                <span className="inline-flex items-center gap-2">
                  <Icon size={14} className="text-ink-muted" />
                  {section.title}
                </span>
              }
              subtitle={section.description}
            />
            <CardBody className="!p-0">
              <div className="divide-y divide-line">
                {items.map((item) => (
                  <ConfigRow key={item.key} item={item} onSaved={() => refetch()} />
                ))}
              </div>
            </CardBody>
          </Card>
        );
      })}

      {/* Anything unrecognised */}
      {(() => {
        const known = new Set(SECTIONS.flatMap((s) => s.keys));
        const orphans = data.filter((c) => !known.has(c.key));
        if (orphans.length === 0) return null;
        return (
          <Card>
            <CardHeader title="Other" subtitle="Custom keys not yet grouped." />
            <CardBody className="!p-0">
              <div className="divide-y divide-line">
                {orphans.map((item) => (
                  <ConfigRow key={item.key} item={item} onSaved={() => refetch()} />
                ))}
              </div>
            </CardBody>
          </Card>
        );
      })()}
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────
   One row = one configuration key. Picks the right editor by shape.
   ────────────────────────────────────────────────────────────────── */
function ConfigRow({ item, onSaved }) {
  const toast = useToast();
  const [draft, setDraft]   = useState(item.value);
  const [error, setError]   = useState(null);

  useEffect(() => { setDraft(item.value); }, [item.value]);

  const dirty = useMemo(
    () => JSON.stringify(draft) !== JSON.stringify(item.value),
    [draft, item.value],
  );

  const saveMut = useMutation({
    mutationFn: (value) => api.updateSetting(item.key, value),
    onSuccess: () => {
      toast.push({ kind: "success", title: "Saved", description: item.key });
      setError(null);
      onSaved?.();
    },
    onError: (e) => {
      setError(e.message);
      toast.push({ kind: "error", title: "Save failed", description: e.message });
    },
  });

  const editor = useMemo(() => editorFor(item.key, draft, setDraft, setError), [item.key, draft]);

  return (
    <div className="px-5 py-4 grid lg:grid-cols-[260px_1fr_auto] gap-4 items-start">
      <div>
        <p className="font-mono text-xs text-ink">{item.key}</p>
        {item.description && (
          <p className="mt-1 text-xs text-ink-muted leading-relaxed">{item.description}</p>
        )}
      </div>
      <div>
        {editor}
        {error && <p className="mt-1.5 text-xs text-bad">{error}</p>}
      </div>
      <div className="flex items-center gap-2">
        <button
          className="btn-ghost"
          onClick={() => { setDraft(item.value); setError(null); }}
          disabled={!dirty}
        >
          Revert
        </button>
        <button
          className="btn-primary"
          onClick={() => { if (!error) saveMut.mutate(draft); }}
          disabled={!dirty || saveMut.isPending || !!error}
        >
          <Save size={14} />
          Save
        </button>
      </div>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────
   Editor selector — returns the appropriate input(s) for a given key.
   ────────────────────────────────────────────────────────────────── */
function editorFor(key, value, setValue, setError) {
  // Special-cased editors first
  if (key === "fraud_counts")   return <FraudCountsEditor value={value} onChange={setValue} />;
  if (key === "income_buckets") return <IncomeBucketsEditor value={value} onChange={setValue} setError={setError} />;
  if (key === "cards_per_user") return <RangeEditor value={value} onChange={setValue} labels={["min", "max"]} integer />;

  // Heuristics by key suffix / shape
  if (key.endsWith("_date"))                   return <DateEditor value={value} onChange={setValue} />;
  if (key.endsWith("_prob"))                   return <NumberEditor value={value} onChange={setValue} step="0.01" min="0" max="1" suffix="probability (0–1)" />;
  if (key.endsWith("_uzs") || key.endsWith("_amount") || key.endsWith("_income") || key === "monthly_income_limit") {
    return <NumberEditor value={value} onChange={setValue} integer suffix="UZS" />;
  }
  if (key.endsWith("_seconds")) return <NumberEditor value={value} onChange={setValue} integer suffix="seconds" />;
  if (key.endsWith("_minutes")) return <NumberEditor value={value} onChange={setValue} integer suffix="minutes" />;
  if (key.endsWith("_hours") || key.endsWith("_h")) return <NumberEditor value={value} onChange={setValue} integer suffix="hours" />;
  if (key.endsWith("_chunk_size")) return <NumberEditor value={value} onChange={setValue} integer suffix="rows / commit" />;
  if (key.endsWith("_size")) return <NumberEditor value={value} onChange={setValue} integer suffix="rows" />;
  if (key.endsWith("_count") || key.endsWith("_year") || key === "random_seed" || key === "num_users" || key === "num_merchants" || key === "family_burst_mcc") {
    return <NumberEditor value={value} onChange={setValue} integer />;
  }

  // Tuples like (min, max) / (lo, hi) / [a, b]
  if (Array.isArray(value) && value.length === 2 && value.every((v) => typeof v === "number")) {
    const integer = key.includes("hour") || key.includes("count") || key.includes("seconds");
    const labels = key.includes("ratio") ? ["min ratio", "max ratio"]
                 : key.includes("amount") ? ["min UZS", "max UZS"]
                 : key.includes("hour") ? ["start hour", "end hour"]
                 : ["min", "max"];
    return <RangeEditor value={value} onChange={setValue} labels={labels} integer={integer} />;
  }

  // List of numbers (like microloan_amounts, salami_fail_amounts, ato_probe_amounts)
  if (Array.isArray(value) && value.every((v) => typeof v === "number")) {
    return <NumberListEditor value={value} onChange={setValue} />;
  }

  // List of strings
  if (Array.isArray(value) && value.every((v) => typeof v === "string" || v === null)) {
    return <StringListEditor value={value} onChange={setValue} />;
  }

  // Anything else: JSON textarea
  return <JsonEditor value={value} onChange={setValue} setError={setError} />;
}

/* ──────────────────────────────────────────────────────────────────
   Editors
   ────────────────────────────────────────────────────────────────── */
function NumberEditor({ value, onChange, integer, step, min, max, suffix }) {
  return (
    <div className="flex items-center gap-2">
      <input
        type="number"
        className="input !w-44"
        value={value ?? ""}
        step={step || (integer ? 1 : "any")}
        min={min} max={max}
        onChange={(e) => {
          const n = e.target.value === "" ? "" : Number(e.target.value);
          onChange(integer ? Math.trunc(n || 0) : n);
        }}
      />
      {suffix && <span className="text-xs text-ink-muted">{suffix}</span>}
    </div>
  );
}

function DateEditor({ value, onChange }) {
  // value is "YYYY-MM-DD" already
  return (
    <input
      type="date"
      className="input !w-52"
      value={value || ""}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function RangeEditor({ value, onChange, labels = ["min", "max"], integer }) {
  const [a, b] = Array.isArray(value) ? value : [0, 0];
  const update = (idx, v) => {
    const n = v === "" ? 0 : Number(v);
    const nn = integer ? Math.trunc(n) : n;
    const next = idx === 0 ? [nn, b] : [a, nn];
    onChange(next);
  };
  return (
    <div className="flex items-center gap-3">
      <label className="flex items-center gap-2 text-xs text-ink-muted">
        {labels[0]}
        <input
          type="number" className="input !w-32"
          value={a ?? 0}
          step={integer ? 1 : "any"}
          onChange={(e) => update(0, e.target.value)}
        />
      </label>
      <span className="text-ink-muted">→</span>
      <label className="flex items-center gap-2 text-xs text-ink-muted">
        {labels[1]}
        <input
          type="number" className="input !w-32"
          value={b ?? 0}
          step={integer ? 1 : "any"}
          onChange={(e) => update(1, e.target.value)}
        />
      </label>
    </div>
  );
}

function NumberListEditor({ value, onChange }) {
  const [text, setText] = useState((value || []).join(", "));
  useEffect(() => { setText((value || []).join(", ")); }, [value]);
  return (
    <input
      type="text"
      className="input"
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        const parts = e.target.value
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean)
          .map((s) => Number(s))
          .filter((n) => !Number.isNaN(n));
        onChange(parts);
      }}
      placeholder="comma-separated numbers"
    />
  );
}

function StringListEditor({ value, onChange }) {
  const [text, setText] = useState(
    (value || []).map((s) => (s == null ? "" : s)).join(", "),
  );
  useEffect(() => {
    setText((value || []).map((s) => (s == null ? "" : s)).join(", "));
  }, [value]);
  return (
    <textarea
      className="input min-h-[64px] font-mono text-xs"
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        const parts = e.target.value.split(",").map((s) => {
          const t = s.trim();
          return t === "" ? null : t;
        });
        onChange(parts);
      }}
      placeholder="comma-separated values; empty entries become null"
    />
  );
}

function FraudCountsEditor({ value, onChange }) {
  const entries = Object.entries(value || {});
  const total = entries.reduce((a, [, v]) => a + Number(v || 0), 0);
  return (
    <div className="card !shadow-none">
      <div className="grid grid-cols-2 gap-px bg-line">
        {entries.map(([k, v]) => (
          <div key={k} className="bg-white p-3 flex items-center justify-between gap-3">
            <span className="font-mono text-xs text-ink">{k}</span>
            <input
              type="number" min="0" step="1"
              className="input !w-24 !py-1.5 text-right"
              value={v ?? 0}
              onChange={(e) => onChange({ ...(value || {}), [k]: Number(e.target.value) || 0 })}
            />
          </div>
        ))}
      </div>
      <div className="px-3 py-2 text-xs text-ink-muted border-t border-line">
        Total: <span className="font-semibold text-ink">{total.toLocaleString()}</span> incidents
      </div>
    </div>
  );
}

function IncomeBucketsEditor({ value, onChange, setError }) {
  const rows = Array.isArray(value) ? value : [];
  const totalWeight = rows.reduce((a, b) => a + Number(b[2] || 0), 0);
  const update = (i, j, v) => {
    const next = rows.map((r, ri) => ri === i ? r.map((c, ci) => ci === j ? Number(v) : c) : r);
    onChange(next);
    setError(Math.abs(totalWeight - 1) < 0.01 ? null : null);
  };
  const addRow = () => onChange([...rows, [0, 0, 0]]);
  const removeRow = (i) => onChange(rows.filter((_, ri) => ri !== i));

  return (
    <div className="card !shadow-none overflow-hidden">
      <table className="w-full text-xs">
        <thead className="bg-surface-soft text-ink-muted">
          <tr>
            <th className="text-left px-3 py-2 font-medium">Min UZS</th>
            <th className="text-left px-3 py-2 font-medium">Max UZS</th>
            <th className="text-left px-3 py-2 font-medium">Weight</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-line">
              {r.map((cell, j) => (
                <td key={j} className="px-3 py-2">
                  <input
                    type="number"
                    className="input !py-1.5 !w-32"
                    value={cell}
                    step={j === 2 ? "0.01" : "1"}
                    onChange={(e) => update(i, j, e.target.value)}
                  />
                </td>
              ))}
              <td className="pr-3">
                <button className="btn-danger-ghost !px-2 !py-1.5" onClick={() => removeRow(i)}>
                  remove
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex items-center justify-between gap-3 px-3 py-2 border-t border-line bg-surface-soft">
        <p className={`text-xs ${Math.abs(totalWeight - 1) < 0.01 ? "text-good" : "text-warn"}`}>
          weights total: <span className="font-mono">{totalWeight.toFixed(3)}</span>
          {Math.abs(totalWeight - 1) >= 0.01 && " · should sum to 1.0"}
        </p>
        <button className="btn-ghost" onClick={addRow}>+ Add tier</button>
      </div>
    </div>
  );
}

function JsonEditor({ value, onChange, setError }) {
  const [text, setText] = useState(JSON.stringify(value, null, 2));
  useEffect(() => { setText(JSON.stringify(value, null, 2)); }, [value]);
  return (
    <div>
      <textarea
        className="input min-h-[140px] font-mono text-xs leading-relaxed"
        value={text}
        spellCheck={false}
        onChange={(e) => {
          setText(e.target.value);
          try {
            const parsed = JSON.parse(e.target.value);
            onChange(parsed);
            setError(null);
          } catch (err) {
            setError("Invalid JSON: " + err.message);
          }
        }}
      />
      <button
        className="mt-1 text-[11px] text-ink-muted hover:text-ink inline-flex items-center gap-1"
        onClick={() => {
          try {
            const parsed = JSON.parse(text);
            const formatted = JSON.stringify(parsed, null, 2);
            setText(formatted);
            onChange(parsed);
            setError(null);
          } catch (err) {
            setError("Invalid JSON: " + err.message);
          }
        }}
      >
        <RefreshCw size={11} /> format
      </button>
    </div>
  );
}
