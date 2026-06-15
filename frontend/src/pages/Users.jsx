import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Users as UsersIcon } from "lucide-react";

import { api } from "../api/client.js";
import { fmtDate, fmtDateOnly, shortId } from "../lib/format.js";
import { Card } from "../components/Card.jsx";
import { Empty, ErrorBox, Skeleton } from "../components/Empty.jsx";
import { FiltersBar, Select, TextInput, SearchInput } from "../components/Filters.jsx";
import DataTable from "../components/DataTable.jsx";
import Pagination from "../components/Pagination.jsx";
import DetailModal from "../components/DetailModal.jsx";

export default function Users() {
  const [limit, setLimit] = useState(50);
  const [offset, setOffset] = useState(0);
  const [draft, setDraft] = useState({ region: "", gender: "", search: "" });
  const [active, setActive] = useState(draft);
  const [open, setOpen] = useState(null);

  const q = useQuery({
    queryKey: ["users", { limit, offset, ...active }],
    queryFn: () => api.users({ limit, offset, ...active }),
    keepPreviousData: true,
  });

  const apply = () => { setActive(draft); setOffset(0); };
  const reset = () => { const z = { region: "", gender: "", search: "" }; setDraft(z); setActive(z); setOffset(0); };
  const set = (k, v) => setDraft((d) => ({ ...d, [k]: v }));

  return (
    <div className="space-y-4">
      <FiltersBar onApply={apply} onReset={reset}>
        <TextInput value={draft.region} onChange={(v) => set("region", v)} placeholder="Region (e.g. Tashkent)" className="!w-56" />
        <Select value={draft.gender} onChange={(v) => set("gender", v)} placeholder="Gender: any">
          <option value="M">Male</option>
          <option value="F">Female</option>
        </Select>
        <SearchInput value={draft.search} onChange={(v) => set("search", v)} onSubmit={apply} placeholder="search name" />
      </FiltersBar>

      <Card>
        {q.error && <div className="p-4"><ErrorBox error={q.error} /></div>}
        {q.isLoading && <Skeleton className="h-96 m-3" />}
        {q.data && q.data.items.length === 0 && (
          <Empty icon={UsersIcon} title="No users" hint="Adjust filters above." />
        )}
        {q.data && q.data.items.length > 0 && (
          <>
            <DataTable
              rows={q.data.items.map((u) => ({ ...u, id: u.user_id }))}
              onRowClick={async (r) => { try { setOpen(await api.user(r.user_id)); } catch { setOpen(r); } }}
              columns={[
                { key: "user_id",  header: "User ID",
                  render: (r) => <span className="font-mono text-[11px] text-ink-muted">{shortId(r.user_id, 12)}</span> },
                { key: "full_name", header: "Name",
                  render: (r) => <span className="text-ink">{r.full_name}</span> },
                { key: "gender",   header: "Gender",
                  render: (r) => r.gender || "—" },
                { key: "birth_date", header: "Birth date",
                  render: (r) => <span className="text-ink-muted">{fmtDateOnly(r.birth_date)}</span> },
                { key: "region",   header: "Region" },
                { key: "registration_date", header: "Registered",
                  render: (r) => <span className="text-ink-muted">{fmtDate(r.registration_date)}</span> },
              ]}
            />
            <Pagination
              total={q.data.total} limit={limit} offset={offset}
              onChange={setOffset}
              onLimit={(n) => { setLimit(n); setOffset(0); }}
            />
          </>
        )}
      </Card>

      <DetailModal open={!!open} onClose={() => setOpen(null)} title="User" data={open} />
    </div>
  );
}
