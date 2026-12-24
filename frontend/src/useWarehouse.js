import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

const PREVIEW = 6;
// The small pieces of data shared by the menu and the overview. Tables load their own pages.
const SECTIONS = {
  totals: () => api.totals(),
  alerts: () => api.alerts({ limit: PREVIEW }),
  orders: () => api.orders({ limit: PREVIEW, sort: "id", desc: true }),
  movement: () => api.movement(),
};
const EMPTY = { data: null, error: "", loading: false };
const STREAM_KEEP = 20;
const CHECK_EVERY = 1500;

// Loads each section on its own, so one failing service never blanks the others.
export function useWarehouse() {
  const [store, setStore] = useState(() => Object.fromEntries(Object.keys(SECTIONS).map((s) => [s, EMPTY])));
  const [version, setVersion] = useState(0);
  const latest = useRef({});

  const patch = useCallback((name, change) => setStore((s) => ({ ...s, [name]: { ...s[name], ...change } })), []);

  const load = useCallback((...names) => {
    return Promise.all((names.length ? names : Object.keys(SECTIONS)).map(async (name) => {
      const ticket = (latest.current[name] = (latest.current[name] || 0) + 1);
      patch(name, { loading: true });
      let result;
      try {
        result = { data: await SECTIONS[name](), error: "", loading: false };
      } catch (err) {
        result = { error: err.message, loading: false };
      }
      // Ignore a slow answer when a newer request has been made since.
      if (latest.current[name] === ticket) patch(name, result);
    }));
  }, [patch]);

  // Call after anything changes: reloads the shared data and the table on screen.
  const refresh = useCallback(() => {
    setVersion((v) => v + 1);
    return load();
  }, [load]);

  useEffect(() => { load(); }, [load]);

  // Keeps the screen live. Every stock movement adds a transaction, so new totals
  // mean something changed, whoever changed it, and the rest is reloaded too.
  useEffect(() => {
    let timer;
    let stopped = false;
    let seen = null;
    const tick = async () => {
      if (!document.hidden) {
        try {
          const totals = await api.totals();
          if (stopped) return;
          const now = JSON.stringify(totals);
          if (now !== seen) {
            patch("totals", { data: totals, error: "" });
            if (seen !== null) {
              setVersion((v) => v + 1);
              await load("alerts", "orders", "movement");
            }
            seen = now;
          }
        } catch (err) {
          if (stopped) return;
          patch("totals", { error: err.message });
          seen = "";
        }
      }
      if (!stopped) timer = setTimeout(tick, CHECK_EVERY);
    };
    tick();
    return () => { stopped = true; clearTimeout(timer); };
  }, [load, patch]);

  return { store, load, refresh, version };
}

const EVENTS_EVERY = 1000;

// Asks the alert service for products that just dropped below the threshold.
export function useAlertEvents(onEvents) {
  useEffect(() => {
    let timer;
    let stopped = false;
    let cursor = 0;
    const tick = async () => {
      try {
        const { events, cursor: next } = await api.alertEvents(cursor);
        if (stopped) return;
        cursor = next;
        if (events.length) onEvents(events);
      } catch {
        // The alerts section already reports an unreachable service.
      }
      if (!stopped) timer = setTimeout(tick, document.hidden ? 5000 : EVENTS_EVERY);
    };
    tick();
    return () => { stopped = true; clearTimeout(timer); };
  }, [onEvents]);
}

// Time to leave between reviews: longer after a long one, never perfectly regular.
const gapAfter = (row) => 2200 + Math.min(2800, String(row?.comments ?? "").length * 12) + Math.random() * 1400;

// Shows the stream one review at a time, at a pace people can read.
// The service may hand over several new reviews at once (another tab also moves
// the stream forward), so they wait in a queue and still appear one by one.
export function useStream() {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [paused, setPaused] = useState(false);
  const feed = useRef({ queue: [], lastId: null, nextKey: 0 });

  useEffect(() => {
    if (paused) return undefined;
    let timer;
    let stopped = false;
    const f = feed.current;
    const stamp = (row, at) => ({ ...row, key: f.nextKey++, at });

    const tick = async () => {
      // Nobody is watching a hidden tab, so don't use up the stream.
      if (document.hidden) { timer = setTimeout(tick, 1000); return; }
      let shown = null;
      try {
        if (!f.queue.length) {
          const data = await api.stream();
          if (stopped) return;
          const newest = data[data.length - 1];
          if (f.lastId === null) {
            setRows(data.slice(-STREAM_KEEP).map((r) => stamp(r, null)));
          } else if (newest) {
            // A lower id means the dataset ended and started again.
            const from = newest.id < f.lastId ? -1 : f.lastId;
            f.queue = data.filter((r) => r.id > from);
          }
          if (newest) f.lastId = newest.id;
          setError("");
        }
        shown = f.queue.shift();
        if (shown) {
          const row = stamp(shown, Date.now());
          setRows((list) => [...list, row].slice(-STREAM_KEEP));
        }
      } catch (err) {
        if (stopped) return;
        setError(err.message);
      }
      timer = setTimeout(tick, gapAfter(shown));
    };
    tick();
    return () => { stopped = true; clearTimeout(timer); };
  }, [paused]);

  return { rows, error, paused, setPaused };
}
