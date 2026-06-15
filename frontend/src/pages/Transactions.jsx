import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Receipt } from "lucide-react";

import { api } from "../api/client.js";
import { fmtUZS, fmtDate, shortId } from "../lib/format.js";
import { Card } from "../components/Card.jsx";
import { Empty, ErrorBox, Skeleton } from "../components/Empty.jsx";
import { FiltersBar, Select, SearchInput } from "../components/Filters.jsx";
import Badge from "../components/Badge.jsx";
import DataTable from "../components/DataTable.jsx";
import Pagination from "../components/Pagination.jsx";
import DetailModal from "../components/DetailModal.jsx";

const DEFAULTS = {
  is_fraud: "", channel: "", fraud_scenario: "",
  status: "", search: "", sort: "timestamp", order: "desc",
};

export default function Transactions() {
  const [limit, setLimit] = useState(50);
  const [offset, setOffset] = useState(0);
  const [draft, setDraft] = useState(DEFAULTS);
  const [active, setActive] = useState(DEFAULTS);
  const [openTx, setOpenTx] = useState(null);

  const scenariosQ = useQuery({ queryKey: ["scenarios"], queryFn: () => api.scenarios() });
  const channelsQ  = useQuery({ queryKey: ["channels"],  queryFn: () => api.channels()  });

  const txQ = useQuery({
    queryKey: ["transactions", { limit, offset, ...active }],
    queryFn: () => api.transactions({ limit, offset, ...active }),
    keepPreviousData: true,
  });

  const apply = () => { setActive(draft); setOffset(0); };
  const reset = () => { setDraft(DEFAULTS); setActive(DEFAULTS); setOffset(0); };
  const set = (k, v) => setDraft((d) => ({ ...d, [k]: v }));

  return (
    <div className="space-y-4">
      <FiltersBar onApply={apply} onReset={reset}>
        <Select value={draft.is_fraud} onChange={(v) => set("is_fraud", v)} placeholder="Class: any">
          <option value="true">Fraud only</option>
          <option value="false">Legit only</option>
        </Select>
        <Select value={draft.channel} onChange={(v) => set("channel", v)} placeholder="Channel: any">
          {(channelsQ.data || []).map((c) => <option key={c} value={c}>{c}</option>)}
        </Select>
        <Select value={draft.fraud_scenario} onChange={(v) => set("fraud_scenario", v)} placeholder="Scenario: any">
          {(scenariosQ.data || []).map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
        <Select value={draft.status} onChange={(v) => set("status", v)} placeholder="Status: any">
          <option value="Success">Success</option>
          <option value="Failed">Failed</option>
        </Select>
        <SearchInput
          value={draft.search} onChange={(v) => set("search", v)} onSubmit={apply}
          placeholder="search description"
        />
        <Select value={draft.sort} onChange={(v) => set("sort", v)}>
          <option value="timestamp">Sort: timestamp</option>
          <option value="amount_uzs">Sort: amount</option>
          <option value="fraud_scenario">Sort: scenario</option>
        </Select>
        <Select value={draft.order} onChange={(v) => set("order", v)}>
          <option value="desc">Desc</option>
          <option value="asc">Asc</option>
        </Select>
      </FiltersBar>

      <Card>
        {txQ.error && <div className="p-4"><ErrorBox error={txQ.error} /></div>}
        {txQ.isLoading && <Skeleton className="h-96 m-3" />}
        {txQ.data && txQ.data.items.length === 0 && (
          <Empty icon={Receipt} title="No matching transactions" hint="Adjust filters above." />
        )}
        {txQ.data && txQ.data.items.length > 0 && (
          <>
            <DataTable
              rows={txQ.data.items.map((t) => ({ ...t, id: t.tx_id }))}
              rowClass={(r) => r.is_fraud ? "bg-bad-soft/40 hover:!bg-bad-soft" : ""}
              onRowClick={async (r) => {
                try { setOpenTx(await api.transaction(r.tx_id)); }
                catch { setOpenTx(r); }
              }}
              columns={[
                { key: "tx_id", header: "TX ID",
                  render: (r) => <span className="font-mono text-[11px] text-ink-muted">{shortId(r.tx_id, 12)}</span> },
                { key: "timestamp", header: "Timestamp",
                  render: (r) => <span className="text-ink-muted">{fmtDate(r.timestamp)}</span> },
                { key: "amount_uzs", header: "Amount", className: "text-right",
                  render: (r) => <span className="font-mono tabular-nums">{fmtUZS(r.amount_uzs)}</span> },
                { key: "channel", header: "Channel",
                  render: (r) => <Badge mono>{r.channel || "—"}</Badge> },
                { key: "sender_card_id", header: "Sender",
                  render: (r) => <span className="font-mono text-[11px] text-ink-muted">{shortId(r.sender_card_id, 8)}</span> },
                { key: "receiver_card_id", header: "Receiver",
                  render: (r) => r.receiver_card_id
                    ? <span className="font-mono text-[11px] text-ink-muted">{shortId(r.receiver_card_id, 8)}</span>
                    : <span className="text-ink-muted">—</span> },
                { key: "description", header: "Description",
                  render: (r) => r.description
                    ? <span className="text-ink">{r.description}</span>
                    : <span className="text-ink-muted">—</span> },
                { key: "is_fraud", header: "Class",
                  render: (r) => r.is_fraud ? <Badge variant="fraud">FRAUD</Badge> : <Badge variant="legit">legit</Badge> },
                { key: "fraud_scenario", header: "Scenario",
                  render: (r) => r.fraud_scenario
                    ? <Badge variant="accent">{r.fraud_scenario}</Badge>
                    : <span className="text-ink-muted">—</span> },
                { key: "status", header: "Status",
                  render: (r) => <Badge variant={r.status === "Failed" ? "fraud" : "neutral"}>{r.status || "Success"}</Badge> },
              ]}
            />
            <Pagination
              total={txQ.data.total}
              limit={limit} offset={offset}
              onChange={setOffset}
              onLimit={(n) => { setLimit(n); setOffset(0); }}
            />
          </>
        )}
      </Card>

      <DetailModal
        open={!!openTx}
        onClose={() => setOpenTx(null)}
        title={openTx ? `Transaction · ${shortId(openTx.tx_id, 16)}` : "Transaction"}
        data={openTx}
      />
    </div>
  );
}
