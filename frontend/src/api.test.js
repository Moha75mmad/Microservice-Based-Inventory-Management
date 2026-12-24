import { api, reportChart, suggestCodes } from "./api";
import { compact, nowForInput, num, price, signed, toBackendTime } from "./format";
import { fail, installBackend, OFFLINE } from "./testing/backend";

let backend;
beforeEach(() => { backend = installBackend(); });

test("every request goes through the gateway", async () => {
  await Promise.all([api.totals(), api.movement(), api.stream(), api.report(), api.alertEvents(3), api.clearAll()]);
  expect(new Set(backend.calls.map((c) => c.origin))).toEqual(new Set(["http://localhost:8000"]));
  expect(backend.sent("GET /alerts/events")[0].query).toEqual({ after: "3" });
  expect(reportChart("dark")).toBe("http://localhost:8000/inventory/report/chart.png?theme=dark");
});

test("lists leave out empty parameters and return rows", async () => {
  const page = await api.orders({ limit: 5, offset: 0, search: "", sort: undefined, desc: true });
  expect(page.rows[0].customer_name).toBe("Ada");
  expect(page.total).toBe(1);
  expect(backend.sent("GET /orders")[0].query).toEqual({ limit: "5", offset: "0", desc: "true" });
});

test.each([
  [OFFLINE, "Can't reach the API gateway. Check that it is running."],
  [fail(400, "Insufficient stock for the product"), "Insufficient stock for the product"],
  [fail(422, [{ loc: ["body", "quantity"], msg: "too small" }, { loc: ["body", "price"], msg: "missing" }]), "quantity: too small, price: missing"],
  [fail(500, undefined), "The order service returned an error (500)."],
])("errors become readable messages", async (reply, message) => {
  backend.replies["POST /orders/place"] = reply;
  await expect(api.placeOrder({})).rejects.toThrow(message);
});

test("a file is sent as form data", async () => {
  backend.replies["POST /inventory/upload"] = { added: 1 };
  const file = new File(["x"], "items.csv");
  await api.uploadProducts(file);
  expect(backend.sent("POST /inventory/upload")[0].body.get("file").name).toBe("items.csv");
});

test("product code suggestions show the stock", async () => {
  expect((await suggestCodes("P-"))[1]).toEqual({ value: "P-2", label: "Item 2 (3 in stock)" });
  expect(backend.sent("GET /inventory/analyze")[0].query).toEqual({ search: "P-", limit: "20" });
});

test("numbers and times", () => {
  expect([num(1234567), num(0), num(null), price(2), price(undefined)]).toEqual(["1,234,567", "0", "–", "2.00", "–"]);
  expect([signed(5), signed(-1200), signed(0)]).toEqual(["+5", "−1,200", "0"]);
  expect([compact(-6224855), compact(500001), compact(71385, true)]).toEqual(["−6.2M", "500K", "+71.4K"]);
  expect(toBackendTime("2025-01-02T03:04")).toBe("2025-01-02 03:04:00");
  expect(toBackendTime("2025-01-02T03:04:05")).toBe("2025-01-02 03:04:05");
  expect(toBackendTime("2025-01-02T03:04:05.000")).toBe("2025-01-02 03:04:05");
  expect(nowForInput()).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$/);
});
