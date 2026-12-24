// A small stand-in for the API gateway. `replies` maps "METHOD /path" to a value, or to a
// function of { query, body } that returns the value. fail(status, detail) makes an error reply.
export const fail = (status, detail) => ({ failed: true, status, detail });
export const OFFLINE = { offline: true };

const item = (i, quantity) => ({ id: i, product_code: `P-${i}`, name: `Item ${i}`, category: "Tools", quantity, price: 2.5 });

export function installBackend() {
  const replies = {
    "GET /dashboard": { total_inventory_items: 1234, total_transactions: 50, total_orders: 7, total_alerts: 2, unavailable: [] },
    "GET /alerts": { alerts: [{ id: 1, product_code: "P-1", name: "Item 1", quantity: 0 }, { id: 2, product_code: "P-2", name: "Item 2", quantity: 3 }], total: 2, threshold: 5 },
    "GET /alerts/events": { events: [], cursor: 10 },
    "GET /inventory/analyze": { inventory_items: [item(1, 0), item(2, 3), item(3, 5)], total: 3 },
    "GET /inventory/low-stock": { items: [item(2, 3)], total: 1, threshold: 10 },
    "GET /inventory/report": {
      totals: { products: 3, units: 8, value: 1234.5, low_stock: 1 }, low_stock_threshold: 10,
      categories: [{ category: "Tools", products: 3, units: 8, value: 1234.5, low_stock: 1, low_stock_percent: 33.3 }],
    },
    "GET /orders": { orders: [{ id: 9, customer_name: "Ada", product_code: "P-2", quantity: 4, status: "Pending" }], total: 1 },
    "GET /transactions": { transactions: [{ id: 5, product_code: "P-2", change: -4, transaction_type: "Add Order", timestamp: "2025-01-01 10:00:00" }], total: 1 },
    "GET /transactions/summary": [{ transaction_type: "add order", units: -4, count: 1 }],
    "GET /stream_data": [{ id: 0, customer_name: "Reviewer 0", rating: 4, category: "Phones|Display", comments: "Very good" }],
    "POST /inventory/add": {}, "POST /orders/place": {}, "POST /transactions/add": {}, "POST /clear-all-data": {},
  };
  const calls = [];
  global.fetch = async (url, options = {}) => {
    const { origin, pathname, searchParams } = new URL(url);
    const key = `${options.method || "GET"} ${pathname}`;
    const body = typeof options.body === "string" ? JSON.parse(options.body) : options.body;
    const call = { key, origin, query: Object.fromEntries(searchParams), body };
    calls.push(call);
    let reply = replies[key];
    if (typeof reply === "function") reply = await reply(call);
    if (reply === undefined) reply = fail(404, "No such route");
    if (reply === OFFLINE) throw new TypeError("Failed to fetch");
    if (reply.failed) return { ok: false, status: reply.status, json: async () => { if (reply.detail === undefined) throw new Error("not JSON"); return { detail: reply.detail }; } };
    return { ok: true, status: 200, json: async () => reply };
  };
  return { replies, calls, sent: (key) => calls.filter((c) => c.key === key) };
}
