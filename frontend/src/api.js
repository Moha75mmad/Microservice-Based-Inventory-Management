// Every backend call goes through the API gateway, which routes it to the right microservice.
const GATEWAY = "http://localhost:8000";

// FastAPI returns `detail` as a string, or as a list for validation errors.
function readDetail(body) {
  if (!body || !body.detail) return "";
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail)) {
    return body.detail.map((d) => `${(d.loc || []).slice(-1)[0]}: ${d.msg}`).join(", ");
  }
  return "";
}

async function request(service, path, options) {
  let res;
  try {
    res = await fetch(GATEWAY + path, options);
  } catch {
    throw new Error("Can't reach the API gateway. Check that it is running.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(readDetail(body) || `The ${service} service returned an error (${res.status}).`);
  }
  return body;
}

const post = (service, path, data) =>
  request(service, path, {
    method: "POST",
    ...(data && {
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),
  });

// Lists are paged by the backend. params: { limit, offset, search, sort, desc }
async function list(service, path, key, params) {
  const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== ""));
  const body = await request(service, `${path}?${query}`);
  return { ...body, rows: body[key] };
}

export const api = {
  totals: () => request("dashboard", "/dashboard"),
  alerts: (params) => list("alert", "/alerts", "alerts", params),
  alertEvents: (after) => request("alert", `/alerts/events?after=${after}`),
  inventory: (params) => list("inventory", "/inventory/analyze", "inventory_items", params),
  orders: (params) => list("order", "/orders", "orders", params),
  transactions: (params) => list("transaction", "/transactions", "transactions", params),
  movement: () => request("transaction", "/transactions/summary"),
  stream: () => request("stream", "/stream_data"),

  addItem: (data) => post("inventory", "/inventory/add", data),
  placeOrder: (data) => post("order", "/orders/place", data),
  addTransaction: (data) => post("transaction", "/transactions/add", data),
  report: () => request("inventory", "/inventory/report"),
  lowStock: (params) => list("inventory", "/inventory/low-stock", "items", params),
  uploadProducts: (file) => {
    const body = new FormData();
    body.append("file", file);
    return request("data collection", "/inventory/upload", { method: "POST", body });
  },

  loadRetail: () => post("retail import", "/inventory/load-online-retail"),
  clearAll: () => post("transaction", "/clear-all-data"),
};

// Drawn by the inventory service with Matplotlib.
export const reportChart = (theme) => `${GATEWAY}/inventory/report/chart.png?theme=${theme}`;

// Suggestions for the product code fields.
export async function suggestCodes(term) {
  const { rows } = await api.inventory({ search: term, limit: 20 });
  return rows.map((r) => ({ value: r.product_code, label: `${r.name} (${r.quantity} in stock)` }));
}
