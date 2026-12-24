import React, { useEffect, useMemo, useRef, useState } from "react";
import { suggestCodes } from "../api";
import Icon from "./icons";

const ACTIONS = [
  { icon: "plus", label: "Place order", href: "#/orders?new=1" },
  { icon: "plus", label: "Add item", href: "#/inventory?new=1" },
  { icon: "plus", label: "Add transaction", href: "#/transactions?new=1" },
];

// Search box for the whole app: products, pages and actions. Opened with Ctrl+K.
// pages: [{ icon, label, href }]
export default function CommandPalette({ pages, onClose }) {
  const ref = useRef(null);
  const [term, setTerm] = useState("");
  const [products, setProducts] = useState([]);
  const [picked, setPicked] = useState(0);
  const text = term.trim();

  useEffect(() => {
    const el = ref.current;
    if (!el.open) el.showModal();
    el.querySelector("input").focus();
    return () => el.close();
  }, []);

  useEffect(() => {
    if (text.length < 2) { setProducts([]); return undefined; }
    let stale = false;
    const t = setTimeout(() => {
      suggestCodes(text).then((found) => {
        if (stale) return;
        setProducts(found.slice(0, 8).map((p) => (
          { icon: "inventory", label: p.label, code: p.value, href: `#/inventory?q=${encodeURIComponent(p.value)}` })));
      }).catch(() => !stale && setProducts([]));
    }, 200);
    return () => { stale = true; clearTimeout(t); };
  }, [text]);

  const results = useMemo(() => {
    const match = (r) => r.label.toLowerCase().includes(text.toLowerCase());
    return [...products, ...ACTIONS.filter(match), ...pages.filter(match)];
  }, [products, pages, text]);
  const current = Math.min(picked, results.length - 1);

  useEffect(() => {
    ref.current.querySelector("[aria-selected=true]")?.scrollIntoView?.({ block: "nearest" });
  }, [current]);

  const open = (r) => { onClose(); window.location.hash = r.href; };
  const onKeyDown = (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step && results.length) {
      e.preventDefault();
      setPicked((current + step + results.length) % results.length);
    } else if (e.key === "Enter" && results[current]) {
      e.preventDefault();
      open(results[current]);
    }
  };

  return (
    <dialog ref={ref} className="modal palette" aria-label="Search"
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === ref.current && onClose()}>
      <div className="palette-input">
        <Icon name="search" />
        <input value={term} placeholder="Find a product, page or action" aria-label="Find a product, page or action"
          role="combobox" aria-expanded="true" aria-controls="palette-results" autoComplete="off" spellCheck="false"
          aria-activedescendant={results.length ? `palette-${current}` : undefined}
          onChange={(e) => { setTerm(e.target.value); setPicked(0); }} onKeyDown={onKeyDown} />
        <button className="icon-btn" onClick={onClose} aria-label="Close"><Icon name="close" /></button>
      </div>
      <ul id="palette-results" role="listbox" aria-label="Results">
        {results.map((r, i) => (
          <li key={r.href} id={`palette-${i}`} role="option" aria-selected={i === current}
            onMouseMove={() => i !== current && setPicked(i)} onClick={() => open(r)}>
            <Icon name={r.icon} /><span className="grow">{r.label}</span>{r.code && <code>{r.code}</code>}
          </li>
        ))}
      </ul>
      {!results.length && <p className="palette-none">Nothing matches “{text}”.</p>}
    </dialog>
  );
}
