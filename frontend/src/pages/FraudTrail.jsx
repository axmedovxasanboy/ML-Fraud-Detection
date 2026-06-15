import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ShieldAlert, ChevronRight, ChevronDown, Search, Clock,
  History, UserCircle2, User as UserIcon, ArrowRightLeft,
  CreditCard,
} from "lucide-react";

import { api } from "../api/client.js";
import { fmtUZS, fmtDate, fmtNum, shortId } from "../lib/format.js";
import { Card, CardBody, CardHeader } from "../components/Card.jsx";
import { Empty, ErrorBox, Skeleton } from "../components/Empty.jsx";
import Badge from "../components/Badge.jsx";

/*
  Fraud Trail page
  ----------------
  Left:  pick a fraud transaction (filter by scenario / description / amount).
  Right: trail loaded section by section. Each section calls its own
         backend endpoint only when the analyst expands it.

  History sections are user-scoped: they include every transaction the user
  was party to (sender or receiver), across every card they own.
*/

export default function FraudTrail() {
  const [selectedTxId, setSelectedTxId] = useState(null);
  return (
    <div className="grid lg:grid-cols-[380px_1fr] gap-4 items-start">
      <PickerCard selectedTxId={selectedTxId} onSelect={setSelectedTxId} />
      <div>
        {!selectedTxId ? (
          <Card>
            <CardBody>
              <Empty
                icon={ShieldAlert}
                title="Select a fraud transaction to investigate"
                hint="The trail is loaded section by section, on demand — nothing is fetched until you pick one."
              />
            </CardBody>
          </Card>
        ) : (
          <FraudTrailDetail txId={selectedTxId} />
        )}
      </div>
    </div>
  );
}


/* ─── Picker ─────────────────────────────────────────────────────────────── */

function PickerCard({ selectedTxId, onSelect }) {
  const [scenario, setScenario] = useState("");
  const [search, setSearch] = useState("");
  const [minAmount, setMinAmount] = useState("");
  const [maxAmount, setMaxAmount] = useState("");

  const scenariosQ = useQuery({ queryKey: ["scenarios"], queryFn: () => api.scenarios() });

  const listQ = useQuery({
    queryKey: ["fraudTrail", "list", { scenario, search, minAmount, maxAmount }],
    queryFn: () => api.transactions({
      is_fraud: true,
      fraud_scenario: scenario || undefined,
      search: search || undefined,
      min_amount: minAmount ? Number(minAmount) : undefined,
      max_amount: maxAmount ? Number(maxAmount) : undefined,
      limit: 50,
      sort: "timestamp",
      order: "desc",
    }),
  });

  return (
    <Card>
      <CardHeader title="Pick a fraud transaction" subtitle="Filter, then click a row to investigate." />
      <CardBody className="!pt-3 space-y-3">
        <select
          value={scenario}
          onChange={(e) => setScenario(e.target.value)}
          className="input w-full"
        >
          <option value="">All scenarios</option>
          {(scenariosQ.data || []).map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>

        <div className="relative">
          <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-muted" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search description"
            className="input w-full pl-8"
          />
        </div>

        <div className="grid grid-cols-2 gap-2">
          <input
            type="number"
            inputMode="numeric"
            min="0"
            value={minAmount}
            onChange={(e) => setMinAmount(e.target.value)}
            placeholder="Min UZS"
            className="input"
          />
          <input
            type="number"
            inputMode="numeric"
            min="0"
            value={maxAmount}
            onChange={(e) => setMaxAmount(e.target.value)}
            placeholder="Max UZS"
            className="input"
          />
        </div>

        {(scenario || search || minAmount || maxAmount) && (
          <button
            className="text-[11px] text-ink-muted hover:text-ink underline underline-offset-2"
            onClick={() => { setScenario(""); setSearch(""); setMinAmount(""); setMaxAmount(""); }}
          >
            Clear filters
          </button>
        )}

        <div className="border-t border-line -mx-5 mt-3" />

        {listQ.isLoading && <Skeleton className="h-72" />}
        {listQ.error && <ErrorBox error={listQ.error} />}
        {listQ.data && listQ.data.items.length === 0 && (
          <Empty icon={ShieldAlert} title="No fraud transactions match" hint="Try a different filter." />
        )}
        {listQ.data && listQ.data.items.length > 0 && (
          <>
            <p className="text-[11px] text-ink-muted">
              Showing {listQ.data.items.length} of {fmtNum(listQ.data.total)} matching fraud tx
              {listQ.data.total === 1 ? "" : "s"}.
            </p>
            <ul className="divide-y divide-line max-h-[640px] overflow-auto -mx-5">
              {listQ.data.items.map((t) => {
                const active = t.tx_id === selectedTxId;
                return (
                  <li key={t.tx_id}>
                    <button
                      onClick={() => onSelect(t.tx_id)}
                      className={[
                        "w-full text-left px-5 py-2.5 hover:bg-surface-sunken transition-colors",
                        active ? "bg-bad-soft/40 hover:!bg-bad-soft" : "",
                      ].join(" ")}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <Badge variant="accent">{t.fraud_scenario || "fraud"}</Badge>
                        <span className="font-mono text-[11px] text-ink-muted">{shortId(t.tx_id, 10)}</span>
                      </div>
                      <div className="mt-1 flex items-center justify-between gap-2 text-xs">
                        <span className="text-ink-muted">{fmtDate(t.timestamp)}</span>
                        <span className="font-mono tabular-nums text-ink">{fmtUZS(t.amount_uzs)}</span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </CardBody>
    </Card>
  );
}


/* ─── Detail view ───────────────────────────────────────────────────────── */

function FraudTrailDetail({ txId }) {
  const summaryQ = useQuery({
    queryKey: ["fraudTrail", txId, "summary"],
    queryFn: () => api.fraudSummary(txId),
  });

  if (summaryQ.isLoading) return <Skeleton className="h-96" />;
  if (summaryQ.error) return <ErrorBox error={summaryQ.error} />;
  const summary = summaryQ.data;
  const hasReceiver = !!summary.transaction.receiver_card_id;

  return (
    <div className="space-y-4">
      <SummaryCard summary={summary} />

      <Section
        title="Account context"
        subtitle="Sender and receiver profiles for this transaction"
        icon={UserIcon}
        loader={() => api.fraudAccount(txId)}
        cacheKey={["fraudTrail", txId, "account"]}
        render={(d) => <AccountSection data={d} hasReceiver={hasReceiver} />}
      />

      <HistorySection
        txId={txId}
        subject="sender"
        direction="before"
        title="Sender — activity before"
        subtitle="Every transaction this user was party to (any of their cards) before the flagged tx"
      />

      <HistorySection
        txId={txId}
        subject="sender"
        direction="after"
        title="Sender — activity after"
        subtitle="Every transaction after the flagged tx — the cash-out leg, follow-on probes, etc."
      />

      {hasReceiver && (
        <ReceiverProfileSection txId={txId} />
      )}

      {hasReceiver && (
        <HistorySection
          txId={txId}
          subject="receiver"
          direction="all"
          title="Receiver — full activity"
          subtitle="Every transaction across all of the receiver's cards (before and after the flagged tx)"
        />
      )}

      <Section
        title="Counterparties"
        subtitle="Distinct senders that paid into any of this user's cards — useful for smurfing / funneling"
        icon={ArrowRightLeft}
        loader={(opts) => api.fraudCounterparties(txId, opts)}
        cacheKey={["fraudTrail", txId, "counterparties"]}
        windowOptions={[60, 360, 1440, 10080]}
        defaultWindow={360}
        render={(d) => <CounterpartiesSection data={d} />}
      />
    </div>
  );
}


/* ─── Summary card ──────────────────────────────────────────────────────── */

function SummaryCard({ summary }) {
  const tx = summary.transaction;
  return (
    <Card>
      <div className="px-5 py-4 border-b border-line bg-bad-soft/30">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <Badge variant="fraud">FRAUD</Badge>
              {tx.fraud_scenario && <Badge variant="accent">{tx.fraud_scenario}</Badge>}
              <span className="font-mono text-[11px] text-ink-muted">{shortId(tx.tx_id, 16)}</span>
            </div>
            <p className="mt-2 text-xl font-semibold text-ink tabular-nums font-mono">
              {fmtUZS(tx.amount_uzs)}
            </p>
            <p className="text-xs text-ink-muted mt-0.5 flex items-center gap-1.5">
              <Clock size={12} /> {fmtDate(tx.timestamp)}
            </p>
          </div>
        </div>
      </div>

      {summary.scenario_explanation && (
        <CardBody className="!py-3 border-b border-line">
          <p className="text-sm text-ink">{summary.scenario_explanation}</p>
        </CardBody>
      )}

      <CardBody className="!pt-3">
        <p className="label mb-2">Detection signals</p>
        <ul className="grid sm:grid-cols-2 gap-2">
          {summary.signals.map((s, i) => (
            <li
              key={i}
              className={[
                "flex items-start gap-2 rounded-md border px-3 py-2 text-xs",
                s.severity === "high"
                  ? "bg-bad-soft border-bad/30 text-bad"
                  : s.severity === "medium"
                  ? "bg-warn-soft border-warn/30 text-warn"
                  : "bg-surface-sunken border-line text-ink",
              ].join(" ")}
            >
              <span className="shrink-0 font-medium">{s.label}:</span>
              <span className="font-mono break-all">{s.value}</span>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}


/* ─── Generic collapsible section ───────────────────────────────────────── */

function Section({
  title, subtitle, icon: Icon, loader, cacheKey, render,
  windowOptions, defaultWindow,
  initiallyOpen = false,
  rightHeader = null,
}) {
  const [open, setOpen] = useState(initiallyOpen);
  const [windowMin, setWindowMin] = useState(defaultWindow);

  const q = useQuery({
    queryKey: [...cacheKey, windowMin],
    queryFn: () => loader(windowOptions ? { window_minutes: windowMin } : undefined),
    enabled: open,
  });

  return (
    <Card>
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between gap-3 px-5 py-4 hover:bg-surface-sunken/40 transition-colors"
      >
        <div className="flex items-center gap-3 min-w-0">
          {Icon && (
            <span className="shrink-0 inline-flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent">
              <Icon size={14} />
            </span>
          )}
          <div className="text-left min-w-0">
            <h3 className="text-sm font-semibold text-ink">{title}</h3>
            {subtitle && <p className="text-xs text-ink-muted mt-0.5 truncate">{subtitle}</p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {rightHeader}
          {open ? <ChevronDown size={16} className="text-ink-muted" /> : <ChevronRight size={16} className="text-ink-muted" />}
        </div>
      </button>

      {open && (
        <div className="border-t border-line">
          {windowOptions && (
            <div className="px-5 py-3 border-b border-line flex items-center gap-2 flex-wrap">
              <span className="text-xs text-ink-muted">Window:</span>
              {windowOptions.map((m) => (
                <button
                  key={m}
                  onClick={() => setWindowMin(m)}
                  className={[
                    "px-2 py-1 rounded-md text-[11px] font-mono border transition-colors",
                    m === windowMin
                      ? "bg-accent text-white border-accent"
                      : "bg-white text-ink-muted border-line hover:bg-surface-sunken",
                  ].join(" ")}
                >
                  {fmtWindow(m)}
                </button>
              ))}
            </div>
          )}
          <div className="p-5">
            {q.isLoading && <Skeleton className="h-32" />}
            {q.error && <ErrorBox error={q.error} />}
            {q.data && render(q.data)}
          </div>
        </div>
      )}
    </Card>
  );
}

function fmtWindow(min) {
  if (min < 60) return `${min}m`;
  if (min < 1440) return `${Math.round(min / 60)}h`;
  return `${Math.round(min / 1440)}d`;
}


/* ─── Account section ───────────────────────────────────────────────────── */

function AccountSection({ data, hasReceiver }) {
  return (
    <div className="space-y-3">
      <div className="grid sm:grid-cols-2 gap-4">
        <ProfileBlock title="Sender" card={data.sender_card} user={data.sender_user} cardCount={data.sender_card_count} />
        {hasReceiver && data.receiver_card && (
          <ProfileBlock title="Receiver" card={data.receiver_card} user={data.receiver_user} cardCount={data.receiver_card_count} />
        )}
        {!hasReceiver && (
          <div className="rounded-lg border border-dashed border-line p-3 text-xs text-ink-muted">
            No receiver card — this transaction settled against a merchant or had no destination card.
          </div>
        )}
      </div>
      <div className="rounded-md bg-surface-sunken px-3 py-2 text-xs text-ink-muted">
        Sender's card was <span className="font-mono text-ink">{fmtNum(data.account_age_days)}</span> day{data.account_age_days === 1 ? "" : "s"} old at the time of this transaction.
      </div>
    </div>
  );
}

function ProfileBlock({ title, card, user, cardCount }) {
  return (
    <div className="rounded-lg border border-line p-3 space-y-1.5">
      <div className="flex items-center justify-between">
        <p className="label">{title}</p>
        {cardCount != null && (
          <span className="text-[11px] font-mono text-ink-muted">{cardCount} card{cardCount === 1 ? "" : "s"}</span>
        )}
      </div>
      <p className="text-sm font-medium text-ink">{user?.full_name || "—"}</p>
      <p className="text-xs text-ink-muted">
        Born {user?.birth_date} · {user?.region}
      </p>
      <div className="text-[11px] font-mono text-ink-muted space-y-0.5 pt-1 border-t border-line">
        <div>card: {shortId(card.card_id, 14)}</div>
        <div>type: {card.card_type} · bank: {card.bank_mfo}</div>
        {card.is_virtual && <div><Badge variant="warn" mono>virtual</Badge></div>}
        <div>created: {fmtDate(card.created_at)}</div>
      </div>
    </div>
  );
}


/* ─── Receiver profile section ──────────────────────────────────────────── */

function ReceiverProfileSection({ txId }) {
  return (
    <Section
      title="Receiver profile"
      subtitle="The user that received the funds and every card they own"
      icon={UserCircle2}
      loader={() => api.fraudReceiverProfile(txId)}
      cacheKey={["fraudTrail", txId, "receiver-profile"]}
      render={(d) => <ReceiverProfileBody data={d} />}
    />
  );
}

function ReceiverProfileBody({ data }) {
  const u = data.user;
  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-line p-4 bg-surface-sunken/40">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent">
            <UserCircle2 size={20} />
          </span>
          <div>
            <p className="text-sm font-semibold text-ink">{u.full_name}</p>
            <p className="text-xs text-ink-muted">
              {u.gender || "—"} · born {u.birth_date} · {u.region}
            </p>
            <p className="text-[11px] font-mono text-ink-muted">user_id: {shortId(u.user_id, 16)}</p>
            <p className="text-[11px] text-ink-muted">registered: {fmtDate(u.registration_date)}</p>
          </div>
        </div>
      </div>

      <div>
        <p className="label mb-2">Cards held by this user ({data.cards.length})</p>
        <ul className="grid sm:grid-cols-2 gap-2">
          {data.cards.map((c) => {
            const isPrimary = c.card_id === data.primary_card_id;
            return (
              <li
                key={c.card_id}
                className={[
                  "rounded-lg border p-3 text-xs space-y-1",
                  isPrimary
                    ? "border-bad/40 bg-bad-soft/40"
                    : "border-line bg-white",
                ].join(" ")}
              >
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 font-medium text-ink">
                    <CreditCard size={12} />
                    {c.card_type}
                  </span>
                  <div className="flex items-center gap-1">
                    {c.is_virtual && <Badge variant="warn" mono>virtual</Badge>}
                    {isPrimary && <Badge variant="fraud">used in fraud</Badge>}
                  </div>
                </div>
                <p className="font-mono text-ink-muted truncate">{c.card_id}</p>
                <p className="text-ink-muted">bank: {c.bank_mfo} · {c.account_status}</p>
                <p className="text-ink-muted">created: {fmtDate(c.created_at)}</p>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}


/* ─── Paginated history section ─────────────────────────────────────────── */

function HistorySection({ txId, subject, direction, title, subtitle }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(0);
  const [limit] = useState(25);
  const [minAmount, setMinAmount] = useState("");
  const [maxAmount, setMaxAmount] = useState("");
  const [fraudOnly, setFraudOnly] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");

  const offset = page * limit;
  const q = useQuery({
    queryKey: [
      "fraudTrail", txId, "history", subject, direction,
      { offset, limit, minAmount, maxAmount, fraudOnly, statusFilter },
    ],
    queryFn: () => api.fraudHistory(txId, {
      subject,
      direction,
      limit,
      offset,
      min_amount: minAmount ? Number(minAmount) : undefined,
      max_amount: maxAmount ? Number(maxAmount) : undefined,
      fraud_only: fraudOnly || undefined,
      status: statusFilter || undefined,
    }),
    enabled: open,
    keepPreviousData: true,
  });

  const total = q.data?.total ?? 0;
  const items = q.data?.items ?? [];
  const lastPage = Math.max(0, Math.ceil(total / limit) - 1);

  return (
    <Card>
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between gap-3 px-5 py-4 hover:bg-surface-sunken/40 transition-colors"
      >
        <div className="flex items-center gap-3 min-w-0">
          <span className="shrink-0 inline-flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent">
            <History size={14} />
          </span>
          <div className="text-left min-w-0">
            <h3 className="text-sm font-semibold text-ink">{title}</h3>
            <p className="text-xs text-ink-muted mt-0.5 truncate">{subtitle}</p>
          </div>
        </div>
        {open ? <ChevronDown size={16} className="text-ink-muted" /> : <ChevronRight size={16} className="text-ink-muted" />}
      </button>

      {open && (
        <div className="border-t border-line">
          <div className="px-5 py-3 border-b border-line grid sm:grid-cols-[1fr_1fr_auto_auto] gap-2 items-center">
            <input
              type="number" min="0" inputMode="numeric"
              value={minAmount}
              onChange={(e) => { setMinAmount(e.target.value); setPage(0); }}
              placeholder="Min UZS"
              className="input"
            />
            <input
              type="number" min="0" inputMode="numeric"
              value={maxAmount}
              onChange={(e) => { setMaxAmount(e.target.value); setPage(0); }}
              placeholder="Max UZS"
              className="input"
            />
            <select
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(0); }}
              className="input !w-auto"
            >
              <option value="">Any status</option>
              <option value="Success">Success</option>
              <option value="Failed">Failed</option>
            </select>
            <label className="flex items-center gap-1.5 text-xs text-ink-muted whitespace-nowrap pl-1">
              <input
                type="checkbox"
                checked={fraudOnly}
                onChange={(e) => { setFraudOnly(e.target.checked); setPage(0); }}
                className="accent-bad"
              />
              Fraud only
            </label>
          </div>

          <div className="p-5">
            {q.isLoading && <Skeleton className="h-32" />}
            {q.error && <ErrorBox error={q.error} />}
            {q.data && (
              <>
                {items.length === 0 ? (
                  <p className="text-sm text-ink-muted">
                    No transactions match in this scope.
                  </p>
                ) : (
                  <>
                    <p className="text-xs text-ink-muted mb-3">
                      Showing {offset + 1}-{offset + items.length} of {fmtNum(total)}.
                    </p>
                    <ul className="divide-y divide-line">
                      {items.map((t) => <HistoryRow key={t.tx_id} t={t} />)}
                    </ul>
                  </>
                )}

                {total > limit && (
                  <div className="mt-4 flex items-center justify-between text-xs">
                    <button
                      className="btn-ghost !py-1 !px-2"
                      disabled={page === 0}
                      onClick={() => setPage((p) => Math.max(0, p - 1))}
                    >
                      ← Prev
                    </button>
                    <span className="text-ink-muted font-mono">
                      page {page + 1} / {lastPage + 1}
                    </span>
                    <button
                      className="btn-ghost !py-1 !px-2"
                      disabled={page >= lastPage}
                      onClick={() => setPage((p) => Math.min(lastPage, p + 1))}
                    >
                      Next →
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}

function HistoryRow({ t }) {
  return (
    <li className="py-2 grid grid-cols-[auto_1fr_auto] items-center gap-3 text-xs">
      <Badge mono>{t.channel || "—"}</Badge>
      <div className="min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-ink-muted">{fmtDate(t.timestamp)}</span>
          {t.is_fraud && <Badge variant="fraud">FRAUD</Badge>}
          {t.fraud_scenario && <Badge variant="accent">{t.fraud_scenario}</Badge>}
          {t.status === "Failed" && <Badge variant="fraud">Failed</Badge>}
          {t.is_new_device && <Badge variant="warn">new device</Badge>}
        </div>
        <div className="text-[11px] text-ink-muted font-mono mt-0.5 truncate">
          from {shortId(t.sender_card_id, 12)}
          {t.receiver_card_id && <> → to {shortId(t.receiver_card_id, 12)}</>}
          {!t.receiver_card_id && t.merchant_id && <> → merchant {shortId(t.merchant_id, 10)}</>}
          {t.description && <span> · {t.description}</span>}
        </div>
      </div>
      <span className="font-mono tabular-nums text-ink">{fmtUZS(t.amount_uzs)}</span>
    </li>
  );
}


/* ─── Counterparties section ────────────────────────────────────────────── */

function CounterpartiesSection({ data }) {
  if (!data.items.length) {
    return (
      <p className="text-sm text-ink-muted">
        No counterparties paid into this user's cards in the {fmtWindow(data.window_minutes)} window.
      </p>
    );
  }
  return (
    <div>
      <p className="text-xs text-ink-muted mb-3">
        {data.items.length} distinct sender{data.items.length === 1 ? "" : "s"} in the {fmtWindow(data.window_minutes)} window — sorted by transaction count.
      </p>
      <ul className="divide-y divide-line">
        {data.items.map((cp, i) => (
          <li key={cp.card.card_id} className="py-2 grid grid-cols-[auto_1fr_auto_auto] items-center gap-3 text-xs">
            <span className="text-ink-muted font-mono w-5 text-right">{i + 1}</span>
            <div className="min-w-0">
              <p className="text-ink truncate">{cp.user.full_name}</p>
              <p className="text-[11px] text-ink-muted font-mono truncate">
                {shortId(cp.card.card_id, 12)} · {cp.user.region}
              </p>
            </div>
            <Badge mono>{cp.inbound_count}× tx</Badge>
            <span className="font-mono tabular-nums text-ink">{fmtUZS(cp.inbound_sum_uzs)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
