import React, { useEffect, useRef, useState } from "react";
import { num } from "../format";
import Icon from "./icons";
import { Empty, Skeleton } from "./ui";

const PAGE_SIZE = 50;
const NO_SORT = {};

// A table whose paging, search and sorting are done by the backend.
// columns: [{ key, label, numeric, unsortable, render(row) }]
// fetchPage({ limit, offset, search, sort, desc }) -> { rows, total }
// version: change it to reload the page on screen.
export default function DataTable({ label, columns, fetchPage, version, initialSort = NO_SORT, initialSearch = "", empty }) {
  const [query, setQuery] = useState(initialSearch);
  const [term, setTerm] = useState(initialSearch);
  const [sort, setSort] = useState(initialSort);
  const [page, setPage] = useState(1);
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);

  // Search once typing pauses, not on every key.
  useEffect(() => {
    const next = query.trim();
    if (next === term) return undefined;
    const t = setTimeout(() => { setTerm(next); setPage(1); }, 250);
    return () => clearTimeout(t);
  }, [query, term]);

  useEffect(() => {
    let stale = false;
    // Only dim the table when an answer is slow, so live updates do not flicker.
    const dim = setTimeout(() => setBusy(true), 300);
    fetchPage({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE, search: term, sort: sort.key, desc: sort.desc })
      .then((r) => {
        if (stale) return;
        clearTimeout(dim);
        const last = Math.max(1, Math.ceil(r.total / PAGE_SIZE));
        if (page > last) { setPage(last); return; }
        setResult({ ...r, term, page });
        setError("");
        setBusy(false);
      })
      .catch((err) => { clearTimeout(dim); if (!stale) { setError(err.message); setBusy(false); } });
    return () => { stale = true; clearTimeout(dim); };
  }, [fetchPage, version, retry, term, sort, page]);

  // A new page, search or order starts at its first row; live updates keep the position.
  const wrap = useRef(null);
  useEffect(() => { if (wrap.current) wrap.current.scrollTop = 0; }, [term, sort, page]);

  if (error && !result) {
    return (
      <div className="empty" role="alert">
        <strong>Couldn't load this data</strong>
        <p>{error}</p>
        <button className="btn" onClick={() => setRetry(retry + 1)}>Try again</button>
      </div>
    );
  }
  if (!result) return <Skeleton rows={8} />;
  if (!result.total && !result.term && !query) return empty;

  const { rows, total } = result;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const start = (result.page - 1) * PAGE_SIZE;
  const toggle = (key) => {
    setSort((s) => ({ key, desc: s.key === key && !s.desc }));
    setPage(1);
  };

  return (
    <>
      <div className="table-tools">
        <div className="search-field">
          <Icon name="search" size={18} />
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder={`Search ${label.toLowerCase()}`} aria-label={`Search ${label.toLowerCase()}`} />
        </div>
        <span className="count">
          {total ? `${num(start + 1)}–${num(start + rows.length)} of ${num(total)}` : "0 results"}
        </span>
      </div>
      {error && <p className="stale" role="alert">Showing older data. {error}</p>}
      {total ? (
        <div ref={wrap} className={`table-wrap ${busy ? "busy" : ""}`} aria-busy={busy}>
          <table>
            <caption className="sr-only">{label}</caption>
            <thead>
              <tr>
                {columns.map((c) => {
                  const active = sort.key === c.key;
                  return (
                    <th key={c.key} className={c.numeric ? "n" : ""}
                      aria-sort={active ? (sort.desc ? "descending" : "ascending") : undefined}>
                      {c.unsortable ? <span className={c.hideLabel ? "sr-only" : ""}>{c.label}</span> : (
                        <button onClick={() => toggle(c.key)}>
                          {c.label}<i aria-hidden="true">{active ? (sort.desc ? "↓" : "↑") : ""}</i>
                        </button>
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.id ?? start + i}>
                  {columns.map((c) => (
                    <td key={c.key} className={c.numeric ? "n" : ""}>{c.render ? c.render(r) : r[c.key]}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty title={`Nothing matches “${result.term}”`}>Try a shorter or different search.</Empty>
      )}
      {pages > 1 && (
        <nav className="pager" aria-label={`${label} pages`}>
          <button className="btn" onClick={() => setPage(page - 1)} disabled={page === 1}><Icon name="previous" size={16} />Previous</button>
          <span>Page {num(page)} of {num(pages)}</span>
          <button className="btn" onClick={() => setPage(page + 1)} disabled={page === pages}>Next<Icon name="next" size={16} /></button>
        </nav>
      )}
    </>
  );
}
