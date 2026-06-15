export const fmtNum = (n) =>
  n == null ? "—" : Number(n).toLocaleString("en-US");

export const fmtUZS = (n) =>
  n == null
    ? "—"
    : Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 }) + " UZS";

export const fmtDate = (s) => (s ? new Date(s).toLocaleString() : "—");
export const fmtDateOnly = (s) => (s ? new Date(s).toLocaleDateString() : "—");

export const shortId = (s, n = 8) => (s ? s.slice(0, n) + "…" : "—");

export const pretty = (v) =>
  v == null
    ? ""
    : typeof v === "string"
    ? v
    : JSON.stringify(v, null, 2);
