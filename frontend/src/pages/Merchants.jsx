import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Store } from "lucide-react";

import { api } from "../api/client.js";
import { shortId } from "../lib/format.js";
import { Card } from "../components/Card.jsx";
import { Empty, ErrorBox, Skeleton } from "../components/Empty.jsx";
import { FiltersBar, Select, TextInput, SearchInput } from "../components/Filters.jsx";
import Badge from "../components/Badge.jsx";
import DataTable from "../components/DataTable.jsx";
import Pagination from "../components/Pagination.jsx";
import DetailModal from "../components/DetailModal.jsx";

export default function Merchants() {
  const [limit, setLimit] = useState(50);
  const [offset, setOffset] = useState(0);
  const [draft, setDraft] = useState({ region: "", mcc_code: "", is_online: "", search: "" });
  const [active, setActive] = useState(draft);
  const [open, setOpen] = useState(null);

  const q = useQuery({
    queryKey: ["merchants", { limit, offset, ...active }],
    queryFn: () => {
      const a = { ...active };
      if (a.is_online === "") delete a.is_online;
      return api.merchants({ limit, offset, ...a });
    },
    keepPreviousData: true,
  });

  const apply = () => { setActive(draft); setOffset(0); };
  const reset = () => { const z = { region: "", mcc_code: "", is_online: "", search: "" }; setDraft(z); setActive(z); setOffset(0); };
  const set = (k, v) => setDraft((d) => ({ ...d, [k]: v }));

  return (
    <div className="space-y-4">
      <FiltersBar onApply={apply} onReset={reset}>
        <TextInput value={draft.region} onChange={(v) => set("region", v)} placeholder="Region" className="!w-44" />
        <TextInput value={draft.mcc_code} onChange={(v) => set("mcc_code", v)} placeholder="MCC code" type="number" className="!w-32" />
        <Select value={draft.is_online} onChange={(v) => set("is_online", v)} placeholder="Online: any">
          <option value="true">Online</option>
          <option value="false">Offline</option>
        </Select>
        <SearchInput value={draft.search} onChange={(v) => set("search", v)} onSubmit={apply} placeholder="search name" />
      </FiltersBar>

      <Card>
        {q.error && <div className="p-4"><ErrorBox error={q.error} /></div>}
        {q.isLoading && <Skeleton className="h-96 m-3" />}
        {q.data && q.data.items.length === 0 && (
          <Empty icon={Store} title="No merchants" hint="Adjust filters above." />
        )}
        {q.data && q.data.items.length > 0 && (
          <>
            <DataTable
              rows={q.data.items.map((m) => ({ ...m, id: m.merchant_id }))}
              onRowClick={async (r) => { try { setOpen(await api.merchant(r.merchant_id)); } catch { setOpen(r); } }}
              columns={[
                { key: "merchant_id",   header: "ID",
                  render: (r) => <span className="font-mono text-[11px] text-ink-muted">{shortId(r.merchant_id, 10)}</span> },
                { key: "merchant_name", header: "Name" },
                { key: "mcc_code",      header: "MCC",
                  render: (r) => <span className="font-mono">{r.mcc_code}</span> },
                { key: "region",        header: "Region" },
                { key: "is_online",     header: "Channel",
                  render: (r) => <Badge variant={r.is_online ? "accent" : "neutral"}>{r.is_online ? "online" : "offline"}</Badge> },
              ]}
            />
            <Pagination total={q.data.total} limit={limit} offset={offset}
                        onChange={setOffset} onLimit={(n) => { setLimit(n); setOffset(0); }} />
          </>
        )}
      </Card>

      <DetailModal open={!!open} onClose={() => setOpen(null)} title="Merchant" data={open} />
    </div>
  );
}
