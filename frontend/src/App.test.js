import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { fail, installBackend, OFFLINE } from "./testing/backend";

// jsdom has no canvas, so a chart is shown as its text label.
jest.mock("chart.js", () => ({ Chart: { register: () => {}, defaults: { font: {} } } }));
jest.mock("react-chartjs-2", () => ({ Bar: (p) => <div role="img" aria-label={p["aria-label"]} /> }));

let backend;
beforeEach(() => {
  backend = installBackend();
  localStorage.clear();
  document.documentElement.dataset.theme = "light";
});

async function open(route) {
  window.location.hash = `#/${route}`;
  render(<App />);
  await screen.findByRole("heading", { level: 1 });
}
const go = async (route) => act(async () => { window.location.hash = `#/${route}`; await new Promise((r) => setTimeout(r, 20)); });
const panel = (title) => screen.getByRole("heading", { level: 2, name: title }).closest("section");
const cells = () => screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));

describe("navigation", () => {
  test.each([
    ["overview", "Overview"], ["inventory", "Inventory"], ["orders", "Orders"], ["transactions", "Transactions"],
    ["alerts", "Alerts"], ["report", "Report"], ["feedback", "Customer feedback"], ["data", "Data tools"], ["nonsense", "Overview"],
  ])("#/%s opens %s", async (route, title) => {
    await open(route);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(title);
    const current = within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link").filter((a) => a.getAttribute("aria-current"));
    expect(current).toHaveLength(1);
    await screen.findByText("2", { selector: ".side em" });   // number of alerts in the menu
  });

  test("the theme button switches and remembers the theme", async () => {
    await open("overview");
    await userEvent.click(screen.getByRole("button", { name: "Dark mode" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("theme")).toBe("dark");
    expect(screen.getByRole("button", { name: "Light mode" })).toBeInTheDocument();
  });

  test("Refresh data loads everything again", async () => {
    await open("orders");
    await screen.findByText("Ada");
    const before = backend.sent("GET /orders").length;
    await userEvent.click(screen.getByRole("button", { name: "Refresh data" }));
    await waitFor(() => expect(backend.sent("GET /orders").length).toBeGreaterThan(before + 1));
  });
});

describe("finding things", () => {
  const box = () => screen.getByRole("combobox", { name: "Find a product, page or action" });
  const options = () => screen.getAllByRole("option").map((o) => o.textContent);

  test("Ctrl+K finds a product and opens it in the inventory", async () => {
    await open("overview");
    await userEvent.keyboard("{Control>}k{/Control}");
    await userEvent.type(box(), "P-2");
    await screen.findByRole("option", { name: "Item 2 (3 in stock) P-2" });
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(await screen.findByRole("heading", { level: 1, name: "Inventory" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await screen.findByRole("searchbox")).toHaveValue("P-2");
    expect(backend.sent("GET /inventory/analyze").slice(-1)[0].query).toMatchObject({ search: "P-2", offset: "0" });
  });

  test("pages and actions are listed, filtered and wrap around", async () => {
    await open("overview");
    await userEvent.click(screen.getByRole("button", { name: /Find a product or page/ }));
    expect(options()).toEqual(["Place order", "Add item", "Add transaction", "Overview", "Inventory", "Alerts", "Report", "Orders", "Transactions", "Feedback", "Data tools"]);
    await userEvent.keyboard("{ArrowUp}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Data tools");
    await userEvent.type(box(), "o");
    expect(backend.sent("GET /inventory/analyze")).toEqual([]);          // one letter is too little to ask the backend
    await userEvent.clear(box());
    await userEvent.type(box(), "place");
    expect(options()[0]).toBe("Place order");
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByRole("dialog", { name: "Place new order" })).toBeInTheDocument();
  });

  test("says when nothing matches, and works without the inventory service", async () => {
    backend.replies["GET /inventory/analyze"] = OFFLINE;
    await open("overview");
    await userEvent.keyboard("{Control>}k{/Control}");
    await userEvent.type(box(), "zzz");
    expect(await screen.findByText("Nothing matches “zzz”.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  test("Ctrl+K does not cover an open form", async () => {
    await open("orders?new=1");
    await userEvent.keyboard("{Control>}k{/Control}");
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  });

  test("the same action works twice in a row", async () => {
    await open("overview");
    await go("orders?new=1");
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await go("overview");
    await go("orders?new=1");
    expect(screen.getByRole("dialog", { name: "Place new order" })).toBeInTheDocument();
  });

  test("the menu button opens the menu and choosing a page closes it", async () => {
    await open("overview");
    const button = screen.getByRole("button", { name: "Menu" });
    await userEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "Orders" }));
    await waitFor(() => expect(button).toHaveAttribute("aria-expanded", "false"));
    await userEvent.click(button);
    await userEvent.keyboard("{Escape}");
    expect(button).toHaveAttribute("aria-expanded", "false");
  });

  test("the top bar says when live updates stop", async () => {
    await open("orders");
    expect(await screen.findByText("Live updates")).toBeInTheDocument();
    backend.replies["GET /dashboard"] = OFFLINE;
    expect(await screen.findByText("Updates paused", {}, { timeout: 3000 })).toBeInTheDocument();
  });
});

describe("overview", () => {
  test("shows totals, charts, orders, low stock and feedback", async () => {
    await open("overview");
    expect(await screen.findByText("1,234")).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "Records: Inventory items 1,234, Transactions 50, Orders 7" })).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "Units: Add order −4" })).toBeInTheDocument();
    expect(panel("Recent orders")).toHaveTextContent("AdaP-24Pending");
    expect(panel("Low stock")).toHaveTextContent("Item 2P-23");
    expect(panel("Latest customer feedback")).toHaveTextContent("Very good");
  });

  test("one failing service does not hide the others, and can be retried", async () => {
    const orders = backend.replies["GET /orders"];
    backend.replies["GET /orders"] = fail(503, "This service is not responding right now.");
    await open("overview");
    const alert = await within(panel("Recent orders")).findByRole("alert");
    expect(alert).toHaveTextContent("This service is not responding right now.");
    expect(await screen.findByText("1,234")).toBeInTheDocument();
    backend.replies["GET /orders"] = orders;
    await userEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Ada")).toBeInTheDocument();
  });

  test("a total the dashboard could not get is shown as a dash", async () => {
    backend.replies["GET /dashboard"] = { ...backend.replies["GET /dashboard"], total_orders: null, unavailable: ["total_orders"] };
    await open("overview");
    expect(await screen.findByRole("img", { name: "Records: Inventory items 1,234, Transactions 50" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Orders –" })).toBeInTheDocument();
  });

  test("changes made elsewhere appear without a refresh", async () => {
    await open("overview");
    await screen.findByText("1,234");
    backend.replies["GET /dashboard"] = { ...backend.replies["GET /dashboard"], total_inventory_items: 1235, total_orders: 8 };
    backend.replies["GET /orders"].orders.unshift({ id: 10, customer_name: "Grace", product_code: "P-3", quantity: 1, status: "Pending" });
    expect(await screen.findByText("1,235", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(await screen.findByText("Grace")).toBeInTheDocument();
  });

  test("recovers by itself after the gateway was unreachable", async () => {
    const totals = backend.replies["GET /dashboard"];
    backend.replies["GET /dashboard"] = OFFLINE;
    await open("overview");
    expect((await screen.findAllByText(/Can't reach the API gateway/)).length).toBeGreaterThan(0);
    backend.replies["GET /dashboard"] = totals;
    expect(await screen.findByText("1,234", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.queryByText(/Totals are unavailable/)).not.toBeInTheDocument();
  });
});

describe("tables", () => {
  const last = () => backend.sent("GET /inventory/analyze").slice(-1)[0].query;

  test("stock status follows the alert threshold", async () => {
    await open("inventory");
    await screen.findByText("Item 1");
    await waitFor(() => expect(cells().map((r) => r[5])).toEqual(["Out of stock", "Low", "In stock"]));
    expect(cells()[1].slice(0, 5)).toEqual(["P-2", "Item 2", "Tools", "3", "2.50"]);
  });

  test("a column header sorts, then reverses", async () => {
    await open("inventory");
    await userEvent.click(await screen.findByRole("button", { name: "Price" }));
    await waitFor(() => expect(last()).toMatchObject({ sort: "price", desc: "false" }));
    await userEvent.click(screen.getByRole("button", { name: /Price/ }));
    await waitFor(() => expect(last()).toMatchObject({ sort: "price", desc: "true" }));
    expect(screen.getByRole("columnheader", { name: /Price/ })).toHaveAttribute("aria-sort", "descending");
  });

  test("search waits for typing to stop and goes back to page one", async () => {
    backend.replies["GET /inventory/analyze"] = ({ query }) => query.search
      ? { inventory_items: [], total: 0 }
      : { inventory_items: [{ id: 1, product_code: "P-1", name: "Item 1", category: "A", quantity: 9, price: 1 }], total: 120 };
    await open("inventory");
    expect(await screen.findByText("Page 1 of 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(last().offset).toBe("50"));
    await screen.findByText("Page 2 of 3");
    await userEvent.type(screen.getByRole("searchbox"), "bolt");
    expect(await screen.findByText("Nothing matches “bolt”")).toBeInTheDocument();
    expect(last()).toMatchObject({ search: "bolt", offset: "0" });
    expect(backend.calls.filter((c) => c.query.search && c.query.search !== "bolt")).toEqual([]);
  });

  test("a page that no longer exists falls back to the last one", async () => {
    let total = 120;
    backend.replies["GET /orders"] = () => ({ orders: [{ id: 1, customer_name: "Ada", product_code: "P", quantity: 1, status: "Pending" }], total });
    await open("orders");
    await userEvent.click(await screen.findByRole("button", { name: "Next" }));
    await screen.findByText("Page 2 of 3");
    total = 10;
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("1–1 of 10")).toBeInTheDocument();
  });

  test.each([
    ["inventory", "GET /inventory/analyze", { inventory_items: [], total: 0 }, "The warehouse is empty"],
    ["orders", "GET /orders", { orders: [], total: 0 }, "No orders yet"],
    ["transactions", "GET /transactions", { transactions: [], total: 0 }, "No transactions yet"],
    ["alerts", "GET /alerts", { alerts: [], total: 0, threshold: 5 }, "Stock levels are fine"],
  ])("%s explains when it is empty", async (route, key, reply, text) => {
    backend.replies[key] = reply;
    await open(route);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  test("a failed table can be tried again", async () => {
    const good = backend.replies["GET /transactions"];
    backend.replies["GET /transactions"] = fail(500, "Broken");
    await open("transactions");
    expect(await screen.findByText("Broken")).toBeInTheDocument();
    backend.replies["GET /transactions"] = good;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("−4")).toBeInTheDocument();
  });

  test("the alerts page names the threshold from the service", async () => {
    await open("alerts");
    expect(await screen.findByText("Products with fewer than 5 units left.")).toBeInTheDocument();
    await waitFor(() => expect(cells()).toEqual([["Item 1", "P-1", "0", "Restock"], ["Item 2", "P-2", "3", "Restock"]]));
  });
});

describe("forms", () => {
  const field = (label) => within(screen.getByRole("dialog")).getByLabelText(new RegExp(`^${label}`));
  const submit = (name) => userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name }));

  test("add an item", async () => {
    await open("inventory");
    await userEvent.click(screen.getByRole("button", { name: "Add item" }));
    for (const [label, value] of [["Product code", " X-1 "], ["Category", "Tools"], ["Name", "Saw"], ["Quantity", "12"], ["Price", "3.5"]]) {
      await userEvent.type(field(label), value);
    }
    await submit("Add item");
    expect(await screen.findByText("Saw added to inventory")).toBeInTheDocument();
    expect(backend.sent("POST /inventory/add")[0].body).toEqual({ product_code: "X-1", category: "Tools", name: "Saw", quantity: 12, price: 3.5 });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  test("a refused order keeps the form open with the reason", async () => {
    backend.replies["POST /orders/place"] = fail(400, "Insufficient stock for the product");
    await open("orders");
    await userEvent.click(screen.getByRole("button", { name: "Place order" }));
    await userEvent.type(field("Customer name"), "Ada");
    await userEvent.type(field("Product code"), "P-2");
    await waitFor(() => expect(document.querySelector('datalist option[value="P-2"]')).toHaveTextContent("Item 2 (3 in stock)"));
    await submit("Place order");
    expect(await within(screen.getByRole("dialog")).findByRole("alert")).toHaveTextContent("Insufficient stock for the product");
    expect(field("Customer name")).toHaveValue("Ada");
    backend.replies["POST /orders/place"] = {};
    await submit("Place order");
    expect(await screen.findByText("Order placed for Ada")).toBeInTheDocument();
    expect(backend.sent("POST /orders/place")[1].body).toEqual({ customer_name: "Ada", product_code: "P-2", quantity: 1 });
  });

  test("add a transaction with a negative change", async () => {
    await open("transactions");
    await userEvent.click(screen.getByRole("button", { name: "Add transaction" }));
    await userEvent.type(field("Product code"), "P-2");
    await userEvent.type(field("Change"), "-3");
    await userEvent.type(field("Transaction type"), "Damaged");
    fireEvent.change(field("Time"), { target: { value: "2025-02-03T04:05:06" } });
    await submit("Add transaction");
    expect(await screen.findByText("Transaction recorded for P-2")).toBeInTheDocument();
    expect(backend.sent("POST /transactions/add")[0].body).toEqual({ product_code: "P-2", change: -3, transaction_type: "Damaged", timestamp: "2025-02-03 04:05:06" });
  });

  test("Restock on an alert opens a filled-in transaction", async () => {
    await open("alerts");
    await userEvent.click(await screen.findByRole("link", { name: "Restock Item 2" }));
    await screen.findByRole("dialog", { name: "Add transaction" });
    expect(field("Product code")).toHaveValue("P-2");
    expect(field("Transaction type")).toHaveValue("Restock");
    expect(field("Change")).toHaveFocus();
    await userEvent.type(field("Change"), "40");
    await submit("Add transaction");
    await screen.findByText("Transaction recorded for P-2");
    expect(backend.sent("POST /transactions/add")[0].body).toMatchObject({ product_code: "P-2", change: 40, transaction_type: "Restock" });
  });

  test("the form confirms a known product code", async () => {
    await open("orders?new=1");
    expect(field("Customer name")).toHaveFocus();
    await userEvent.type(field("Product code"), "P-3");
    expect(await within(screen.getByRole("dialog")).findByText("Item 3 (5 in stock)", { selector: "small" })).toBeInTheDocument();
    await userEvent.type(field("Product code"), "9");
    await waitFor(() => expect(within(screen.getByRole("dialog")).queryByText("Item 3 (5 in stock)", { selector: "small" })).not.toBeInTheDocument());
  });

  test("Cancel and the close button send nothing", async () => {
    await open("orders");
    for (const name of ["Cancel", "Close"]) {
      await userEvent.click(screen.getByRole("button", { name: "Place order" }));
      await submit(name);
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    }
    expect(backend.sent("POST /orders/place")).toEqual([]);
  });
});

describe("alert messages", () => {
  test.each([
    [[{ id: 11, name: "Bolt", quantity: 4 }], "Low stock: Bolt has 4 left"],
    [[{ id: 11, name: "Bolt", quantity: 4 }, { id: 12, name: "Nut", quantity: 1 }], "2 products are low on stock"],
  ])("new events are announced once", async (events, text) => {
    backend.replies["GET /alerts/events"] = ({ query }) => query.after === "10" ? { events, cursor: 12 } : { events: [], cursor: Math.max(10, query.after) };
    await open("overview");
    const message = await screen.findByText(text, {}, { timeout: 3000 });
    expect(message).toHaveAttribute("href", "#/alerts");
    await waitFor(() => expect(backend.sent("GET /alerts/events").slice(-1)[0].query.after).toBe("12"), { timeout: 3000 });
    expect(screen.getAllByText(text)).toHaveLength(1);
  });
});

describe("report", () => {
  test("shows totals, the chart, categories and low stock", async () => {
    await open("report");
    expect(await screen.findByText("1,235")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /^Bar charts/ }).src).toMatch(/chart\.png\?theme=light/);
    expect(within(panel("Category figures")).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Tools", "3", "8", "1,234.50", "1", "33.3%"]);
    expect(await within(panel("Products with fewer than 10 units")).findByText("Item 2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dark mode" }));
    expect(screen.getByRole("img", { name: /^Bar charts/ }).src).toMatch(/theme=dark/);
  });

  test("says so when the chart can't be drawn", async () => {
    await open("report");
    fireEvent.error(await screen.findByRole("img", { name: /^Bar charts/ }));
    expect(screen.getByText("Couldn't draw the chart")).toBeInTheDocument();
  });
});

describe("data tools", () => {
  test("upload reports what was skipped", async () => {
    backend.replies["POST /inventory/upload"] = { rows: 1200, added: 1190, skipped: { missing: 3, invalid: 0, duplicate: 5, existing: 2 } };
    await open("data");
    expect(screen.getByRole("button", { name: "Upload file" })).toBeDisabled();
    await userEvent.upload(screen.getByLabelText("Product file"), new File(["x"], "items.csv", { type: "text/csv" }));
    await userEvent.click(screen.getByRole("button", { name: "Upload file" }));
    expect(await screen.findByText("Added 1,190 of 1,200 rows. Skipped: 2 already in the inventory, 5 repeated in the file, 3 missing a value.")).toBeInTheDocument();
  });

  test("a refused upload shows the reason", async () => {
    backend.replies["POST /inventory/upload"] = fail(400, "The file has no 'price' column.");
    await open("data");
    await userEvent.upload(screen.getByLabelText("Product file"), new File(["x"], "items.csv", { type: "text/csv" }));
    await userEvent.click(screen.getByRole("button", { name: "Upload file" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The file has no 'price' column.");
  });

  test("the retail import keeps running while other pages are open", async () => {
    let finish;
    backend.replies["POST /inventory/load-online-retail"] = () => new Promise((r) => { finish = r; });
    await open("data");
    await userEvent.click(screen.getByRole("button", { name: "Load Online Retail data" }));
    await go("orders");
    await go("data");
    expect(screen.getByRole("button", { name: "Importing…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Clear all data" })).toBeDisabled();
    await act(async () => finish({ message: "4 items added" }));
    expect(await screen.findByText("4 items added")).toBeInTheDocument();
    expect(backend.sent("POST /inventory/load-online-retail")).toHaveLength(1);
  });

  test("a failed import shows the reason", async () => {
    backend.replies["POST /inventory/load-online-retail"] = fail(409, "Another import is running.");
    await open("data");
    await userEvent.click(screen.getByRole("button", { name: "Load Online Retail data" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Another import is running.");
  });

  test("clearing data needs a confirmation", async () => {
    await open("data");
    await screen.findByText("2", { selector: ".side em" });
    await userEvent.click(screen.getByRole("button", { name: "Clear all data" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("This deletes 1,234 inventory items, 7 orders and 50 transactions. It can't be undone.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(backend.sent("POST /clear-all-data")).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Clear all data" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Clear all data" }));
    expect(await screen.findByText("All data cleared")).toBeInTheDocument();
    expect(backend.sent("POST /clear-all-data")).toHaveLength(1);
  });
});

describe("live feedback", () => {
  const review = (id, comments = `Text ${id}`) => ({ id, customer_name: `Reviewer ${id}`, rating: 3, category: "A|Battery", comments });
  const names = () => [...document.querySelectorAll(".feed strong")].map((e) => e.textContent);
  // Moves the clock in small steps and lets the replies arrive in between.
  const pass = (ms) => act(async () => {
    for (let t = 0; t < ms; t += 50) {
      jest.advanceTimersByTime(50);
      for (let i = 0; i < 15; i++) await Promise.resolve();
    }
  });
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => { jest.useRealTimers(); window.scrollY = 0; });

  async function start(first) {
    backend.replies["GET /stream_data"] = first;
    window.location.hash = "#/feedback";
    render(<App />);
    await pass(50);
  }

  test("reviews that arrive together are still shown one by one", async () => {
    await start([review(0)]);
    expect(names()).toEqual(["Reviewer 0"]);
    backend.replies["GET /stream_data"] = [0, 1, 2, 3].map((i) => review(i));
    const counts = [];
    for (let i = 0; i < 90; i++) { await pass(200); counts.push(names().length); }
    expect(counts.slice(-1)[0]).toBe(4);
    expect(counts.every((n, i) => !i || n - counts[i - 1] <= 1)).toBe(true);
    expect(counts.indexOf(3) - counts.indexOf(2)).toBeGreaterThanOrEqual(10);   // at least two seconds apart
    expect(names()[0]).toBe("Reviewer 3");
  });

  test("the stream continues when the dataset starts again", async () => {
    await start([review(28), review(29)]);
    backend.replies["GET /stream_data"] = [review(0)];
    await pass(7000);
    expect(names()).toEqual(["Reviewer 0", "Reviewer 29", "Reviewer 28"]);
  });

  test("only the latest twenty stay on screen", async () => {
    await start(Array.from({ length: 20 }, (_, i) => review(i)));
    backend.replies["GET /stream_data"] = Array.from({ length: 20 }, (_, i) => review(i + 1));
    await pass(7000);
    expect(names()).toHaveLength(20);
    expect(names()[0]).toBe("Reviewer 20");
  });

  test("Pause stops the stream and Resume continues it", async () => {
    await start([review(0)]);
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    backend.replies["GET /stream_data"] = [review(0), review(1)];
    await pass(20000);
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(names()).toEqual(["Reviewer 0"]);
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    await pass(100);
    expect(names()[0]).toBe("Reviewer 1");
    expect(screen.getByText("Just now")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    await pass(65000);
    expect(screen.getByText("1 minute ago")).toBeInTheDocument();
  });

  test("a hidden tab does not use up the stream", async () => {
    await start([review(0)]);
    const hidden = jest.spyOn(document, "hidden", "get").mockReturnValue(true);
    await pass(8000);
    const before = backend.sent("GET /stream_data").length;
    await pass(20000);
    expect(backend.sent("GET /stream_data")).toHaveLength(before);
    hidden.mockRestore();
  });

  test("new reviews are counted while someone reads further down", async () => {
    await start([review(0)]);
    window.scrollY = 500;
    fireEvent.scroll(window);
    backend.replies["GET /stream_data"] = [review(0), review(1), review(2)];
    await pass(18000);
    expect(names()).toEqual(["Reviewer 0"]);
    expect(screen.getByRole("button", { name: "2 new reviews" })).toBeInTheDocument();
    window.scrollY = 0;
    fireEvent.scroll(window);
    expect(names()).toEqual(["Reviewer 2", "Reviewer 1", "Reviewer 0"]);
  });

  test("a lost connection is shown and recovers", async () => {
    await start(OFFLINE);
    expect(screen.getByText("Reconnecting")).toBeInTheDocument();
    backend.replies["GET /stream_data"] = [review(0)];
    await pass(8000);
    expect(screen.getByText("Live")).toBeInTheDocument();
    expect(names()).toEqual(["Reviewer 0"]);
  });

  test("a long review can be opened, and line breaks are kept", async () => {
    await start([review(0, `First line\\nSecond line ${"word ".repeat(80)}END`)]);
    const text = () => document.querySelector(".feed .review p").textContent;
    expect(text()).toContain("First line\nSecond line");
    expect(text()).not.toContain("END");
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    expect(text()).toContain("END");
    expect(screen.getByRole("button", { name: "Show less" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "3 out of 5" })).toBeInTheDocument();
    expect(screen.getByText("Battery")).toBeInTheDocument();
  });
});
