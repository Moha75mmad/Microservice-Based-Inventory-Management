import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import CommandPalette from "./components/CommandPalette";
import Icon from "./components/icons";
import { num } from "./format";
import { useAlertEvents, useStream, useWarehouse } from "./useWarehouse";
import Overview from "./pages/Overview";
import Inventory from "./pages/Inventory";
import Orders from "./pages/Orders";
import Transactions from "./pages/Transactions";
import Alerts from "./pages/Alerts";
import Feedback from "./pages/Feedback";
import Report from "./pages/Report";
import DataTools from "./pages/DataTools";

const PAGES = {
  overview: ["Overview", Overview],
  inventory: ["Inventory", Inventory],
  alerts: ["Alerts", Alerts],
  report: ["Report", Report],
  orders: ["Orders", Orders],
  transactions: ["Transactions", Transactions],
  feedback: ["Feedback", Feedback],
  data: ["Data tools", DataTools],
};
const MENU = [
  ["", ["overview"]],
  ["Stock", ["inventory", "alerts", "report"]],
  ["Activity", ["orders", "transactions", "feedback"]],
  ["System", ["data"]],
];
const PAGE_LINKS = Object.entries(PAGES).map(([key, [label]]) => ({ icon: key, label, href: `#/${key}` }));

// "#/orders?new=1" -> the orders page with its form open
const readRoute = () => {
  const [r, query] = window.location.hash.replace(/^#\/?/, "").split("?");
  return { route: PAGES[r] ? r : "overview", params: new URLSearchParams(query) };
};

let nextToast = 1;

function useRoute() {
  const [state, setState] = useState(() => ({ ...readRoute(), visit: 0 }));
  useEffect(() => {
    const onChange = () => { setState((s) => ({ ...readRoute(), visit: s.visit + 1 })); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  useEffect(() => {
    document.title = `${PAGES[state.route][0]} · Warehouse`;
  }, [state.route]);
  return state;
}

function useTheme() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "light");
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch { /* storage is blocked */ }
    setTheme(next);
  };
  return [theme, toggle];
}

export default function App() {
  const { route, params, visit } = useRoute();
  const [theme, toggleTheme] = useTheme();
  const { store, load, refresh, version } = useWarehouse();
  const stream = useStream();
  const [toasts, setToasts] = useState([]);
  const [retail, setRetail] = useState({ busy: false, message: "", error: "" });

  const notify = useCallback((text, warn = false) => {
    const id = nextToast++;
    setToasts((list) => [...list.slice(-3), { id, text, warn }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), warn ? 8000 : 4000);
  }, []);

  const onAlerts = useCallback((events) => {
    const [first] = events;
    notify(events.length === 1
      ? `Low stock: ${first.name} has ${num(first.quantity)} left`
      : `${num(events.length)} products are low on stock`, true);
    refresh();
  }, [notify, refresh]);
  useAlertEvents(onAlerts);

  // Kept here rather than in the page, so it survives moving between pages.
  const startRetail = async () => {
    setRetail({ busy: true, message: "", error: "" });
    try {
      const { message } = await api.loadRetail();
      setRetail({ busy: false, message, error: "" });
      notify("Online Retail data imported");
    } catch (err) {
      setRetail({ busy: false, message: "", error: err.message });
    }
    refresh();
  };

  const clearAll = async () => {
    await api.clearAll();
    setRetail({ busy: false, message: "", error: "" });
    notify("All data cleared");
    refresh();
  };

  const [refreshing, setRefreshing] = useState(false);
  const refreshNow = async () => { setRefreshing(true); await refresh(); setRefreshing(false); };
  const alertCount = store.alerts.data?.total || 0;

  const [menuOpen, setMenuOpen] = useState(false);   // only used on small screens
  const [searching, setSearching] = useState(false);
  const closeSearch = useCallback(() => setSearching(false), []);
  useEffect(() => { setMenuOpen(false); }, [visit]);
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        // An open form keeps the keyboard to itself.
        if (!document.querySelector("dialog[open]")) setSearching(true);
      } else if (e.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const themeLabel = theme === "dark" ? "Light mode" : "Dark mode";
  const Page = PAGES[route][1];

  return (
    <div className="shell">
      <aside className={`side ${menuOpen ? "open" : ""}`} id="menu">
        <a className="brand" href="#/overview">
          <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
            <rect width="40" height="40" rx="10" fill="var(--mark)" />
            <path d="M8 31V15l12-7 12 7v16" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinejoin="round" />
            <path d="M13 25h6v6h-6zM21 25h6v6h-6zM17 17h6v6h-6z" fill="#fff" />
          </svg>
          <span>Warehouse<small>Inventory management</small></span>
        </a>
        <nav aria-label="Main">
          {MENU.map(([group, keys]) => (
            <div key={group}>
              {group && <p>{group}</p>}
              {keys.map((key) => (
                <a key={key} href={`#/${key}`} aria-current={route === key ? "page" : undefined} onClick={() => setMenuOpen(false)}>
                  <Icon name={key} />
                  <span>{PAGES[key][0]}</span>
                  {key === "alerts" && alertCount > 0 && <em>{num(alertCount)}</em>}
                </a>
              ))}
            </div>
          ))}
        </nav>
      </aside>
      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}

      <div className="content">
        <header className="topbar">
          <button className="icon-btn menu-btn" onClick={() => setMenuOpen(!menuOpen)} aria-label="Menu" aria-expanded={menuOpen} aria-controls="menu">
            <Icon name={menuOpen ? "close" : "menu"} />
          </button>
          <button className="search-btn" onClick={() => setSearching(true)}>
            <Icon name="search" size={18} /><span>Find a product or page</span><kbd aria-hidden="true">Ctrl K</kbd>
          </button>
          <span className={`live ${store.totals.error || !store.totals.data ? "" : "on"}`}>
            {store.totals.error ? "Updates paused" : store.totals.data ? "Live updates" : "Connecting"}
          </span>
          <button className={`icon-btn ${refreshing ? "turning" : ""}`} onClick={refreshNow} disabled={refreshing} aria-label="Refresh data" title="Refresh data">
            <Icon name="refresh" />
          </button>
          <button className="icon-btn" onClick={toggleTheme} aria-label={themeLabel} title={themeLabel}>
            <Icon name={theme === "dark" ? "sun" : "moon"} />
          </button>
        </header>
        <main>
          <Page key={visit} params={params} store={store} load={load} refresh={refresh} version={version} notify={notify} stream={stream} theme={theme}
            retail={{ ...retail, start: startRetail }} clearAll={clearAll} />
        </main>
      </div>

      {searching && <CommandPalette pages={PAGE_LINKS} onClose={closeSearch} />}
      <div className="toast-area" role="status">
        {toasts.map((t) => t.warn
          ? <a key={t.id} className="toast warn" href="#/alerts"><Icon name="alerts" />{t.text}</a>
          : <div key={t.id} className="toast"><Icon name="check" />{t.text}</div>)}
      </div>
    </div>
  );
}
