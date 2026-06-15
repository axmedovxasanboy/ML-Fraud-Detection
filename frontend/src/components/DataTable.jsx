/**
 * Minimal table wrapper. `columns` is [{ key, header, render?, className? }],
 * `rows` is the data. `onRowClick` opens the detail modal in pages.
 */
export default function DataTable({ columns, rows, onRowClick, rowClass }) {
  return (
    <div className="overflow-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-surface-soft border-y border-line">
            {columns.map((c) => (
              <th
                key={c.key}
                className="text-left text-[11px] font-medium uppercase tracking-wider text-ink-muted px-3 py-2.5 whitespace-nowrap"
              >
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr
              key={row.id ?? i}
              onClick={() => onRowClick?.(row)}
              className={[
                "border-b border-line/70 hover:bg-surface-soft transition-colors",
                onRowClick ? "cursor-pointer" : "",
                rowClass?.(row) || "",
              ].join(" ")}
            >
              {columns.map((c) => (
                <td
                  key={c.key}
                  className={`px-3 py-2.5 whitespace-nowrap ${c.className || ""}`}
                >
                  {c.render ? c.render(row) : row[c.key] ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
