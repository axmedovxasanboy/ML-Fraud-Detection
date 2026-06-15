import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CreditCard } from "lucide-react";

import { api } from "../api/client.js";
import { fmtUZS, fmtDate, shortId } from "../lib/format.js";
import { Card } from "../components/Card.jsx";
import { Empty, ErrorBox, Skeleton } from "../components/Empty.jsx";
import { FiltersBar, Select, TextInput } from "../components/Filters.jsx";
import Badge from "../components/Badge.jsx";
import DataTable from "../components/DataTable.jsx";
import Pagination from "../components/Pagination.jsx";
import DetailModal from "../components/DetailModal.jsx";

export default function Cards() {
  const [limit, setLimit] = useState(50);
  const [offset, setOffset] = useState(0);
  const [draft, setDraft] = useState({ user_id: "", card_type: "", is_virtual: "", account_status: "" });
  const [active, setActive] = useState(draft);
  const [open, setOpen] = useState(null);

  const q = useQuery({
    queryKey: ["cards", { limit, offset, ...active }],
    queryFn: () => {
      const a = { ...active };
      if (a.is_virtual === "") delete a.is_virtual;
      return api.cards({ limit, offset, ...a });
    },
    keepPreviousData: true,
  });

  const apply = () => { setActive(draft); setOffset(0); };
  const reset = () => { const z = { user_id: "", card_type: "", is_virtual: "", account_status: "" }; setDraft(z); setActive(z); setOffset(0); };
  const set = (k, v) => setDraft((d) => ({ ...d, [k]: v }));

  return (
    <div className="space-y-4">
      <FiltersBar onApply={apply} onReset={reset}>
        <TextInput value={draft.user_id} onChange={(v) => set("user_id", v)} placeholder="User ID" className="!w-72" />
        <Select value={draft.card_type} onChange={(v) => set("card_type", v)} placeholder="Type: any">
          <option value="Uzcard">Uzcard</option>
          <option value="Humo">Humo</option>
        </Select>
        <Select value={draft.is_virtual} onChange={(v) => set("is_virtual", v)} placeholder="Virtual: any">
          <option value="true">Virtual</option>
          <option value="false">Physical</option>
        </Select>
        <Select value={draft.account_status} onChange={(v) => set("account_status", v)} placeholder="Status: any">
          <option value="Active">Active</option>
          <option value="Blocked">Blocked</option>
        </Select>
      </FiltersBar>

      <Card>
        {q.error && <div className="p-4"><ErrorBox error={q.error} /></div>}
        {q.isLoading && <Skeleton className="h-96 m-3" />}
        {q.data && q.data.items.length === 0 && (
          <Empty icon={CreditCard} title="No cards" hint="Adjust filters above." />
        )}
        {q.data && q.data.items.length > 0 && (
          <>
            <DataTable
              rows={q.data.items.map((c) => ({ ...c, id: c.card_id }))}
              onRowClick={async (r) => { try { setOpen(await api.card(r.card_id)); } catch { setOpen(r); } }}
              columns={[
                { key: "card_id",     header: "Card ID",
                  render: (r) => <span className="font-mono text-[11px] text-ink-muted">{shortId(r.card_id, 12)}</span> },
                { key: "card_number", header: "Number",
                  render: (r) => <span className="font-mono">{r.card_number}</span> },
                { key: "card_type",   header: "Type",
                  render: (r) => (
                    <span className="flex items-center gap-1.5">
                      <Badge variant={r.card_type === "Humo" ? "humo" : "uzcard"}>{r.card_type}</Badge>
                      {r.is_virtual && <Badge variant="accent">virtual</Badge>}
                    </span>
                  ) },
                { key: "user_id",     header: "User",
                  render: (r) => <span className="font-mono text-[11px] text-ink-muted">{shortId(r.user_id, 8)}</span> },
                { key: "bank_mfo",    header: "Bank MFO",
                  render: (r) => <span className="font-mono">{r.bank_mfo}</span> },
                { key: "monthly_income_sum", header: "Income", className: "text-right",
                  render: (r) => <span className="font-mono tabular-nums">{fmtUZS(r.monthly_income_sum)}</span> },
                { key: "account_status", header: "Status",
                  render: (r) => <Badge variant={r.account_status === "Blocked" ? "fraud" : "legit"}>{r.account_status}</Badge> },
                { key: "created_at", header: "Created",
                  render: (r) => <span className="text-ink-muted">{fmtDate(r.created_at)}</span> },
              ]}
            />
            <Pagination total={q.data.total} limit={limit} offset={offset}
                        onChange={setOffset} onLimit={(n) => { setLimit(n); setOffset(0); }} />
          </>
        )}
      </Card>

      <DetailModal open={!!open} onClose={() => setOpen(null)} title="Card" data={open} />
    </div>
  );
}
