const API_BASE = "http://127.0.0.1:8000";

async function request(path, { method = "GET", query, body } = {}) {
  let url = API_BASE + path;
  if (query) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) {
      if (v === undefined || v === null || v === "") continue;
      qs.set(k, String(v));
    }
    const s = qs.toString();
    if (s) url += "?" + s;
  }
  const opts = { method, headers: { Accept: "application/json" } };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(url, opts);
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail || detail; } catch (_) {}
    throw new Error(`${r.status} ${detail}`);
  }
  if (r.status === 204) return null;
  return r.json();
}

export const api = {
  health:        ()       => request("/api/health"),
  stats:         ()       => request("/api/stats"),

  transactions:  (q)      => request("/api/transactions", { query: q }),
  transaction:   (id)     => request(`/api/transactions/${encodeURIComponent(id)}`),
  scenarios:     ()       => request("/api/transactions/scenarios"),
  channels:      ()       => request("/api/transactions/channels"),

  users:         (q)      => request("/api/users", { query: q }),
  user:          (id)     => request(`/api/users/${encodeURIComponent(id)}`),

  cards:         (q)      => request("/api/cards", { query: q }),
  card:          (id)     => request(`/api/cards/${encodeURIComponent(id)}`),

  merchants:     (q)      => request("/api/merchants", { query: q }),
  merchant:      (id)     => request(`/api/merchants/${encodeURIComponent(id)}`),

  settings:      ()       => request("/api/settings"),
  setting:       (key)    => request(`/api/settings/${encodeURIComponent(key)}`),
  updateSetting: (key, value, description) =>
    request(`/api/settings/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: { value, description },
    }),
  reseed:        ()       => request("/api/settings/reseed", { method: "POST" }),

  generate:      (body)   => request("/api/generate", { method: "POST", body: body || {} }),
  generateStatus:()       => request("/api/generate/status"),
  jobs:          ()       => request("/api/generate"),
  job:           (id)     => request(`/api/generate/${encodeURIComponent(id)}`),

  schema:        ()       => request("/api/schema"),
  schemaCounts:  ()       => request("/api/schema/counts"),

  fraudSummary:        (id)     => request(`/api/fraud/${encodeURIComponent(id)}/summary`),
  fraudAccount:        (id)     => request(`/api/fraud/${encodeURIComponent(id)}/account`),
  fraudHistory:        (id, q)  => request(`/api/fraud/${encodeURIComponent(id)}/history`, { query: q }),
  fraudReceiverProfile:(id)     => request(`/api/fraud/${encodeURIComponent(id)}/receiver-profile`),
  fraudCounterparties: (id, q)  => request(`/api/fraud/${encodeURIComponent(id)}/counterparties`, { query: q }),
};

export { API_BASE };
