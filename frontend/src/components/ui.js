import React, { useEffect, useRef, useState } from "react";
import Icon from "./icons";

export function PageHead({ title, note, children }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {note && <p>{note}</p>}
      </div>
      {children && <div className="page-actions">{children}</div>}
    </header>
  );
}

export function Panel({ title, action, children, className = "" }) {
  return (
    <section className={`panel ${className}`}>
      {title && (
        <div className="panel-head">
          <h2>{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

const ORDER_STATUS = { pending: "warn", shipped: "info", delivered: "ok" };
export function OrderStatus({ status }) {
  return <span className={`chip ${ORDER_STATUS[String(status).toLowerCase()] || ""}`}>{status}</span>;
}

// How much of the alert threshold is left.
export function StockMeter({ quantity, limit }) {
  const share = limit ? Math.max(0, Math.min(1, quantity / limit)) : 0;
  return <span className={`meter ${quantity > 0 ? "" : "none"}`} aria-hidden="true"><i style={{ width: `${share * 100}%` }} /></span>;
}

export function Empty({ title, children }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function Skeleton({ rows = 4 }) {
  return (
    <div className="skeleton" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <i key={i} />)}
    </div>
  );
}

// Shows loading / error / content for one section of data.
export function Loadable({ section, onRetry, children }) {
  if (section.error && !section.data) {
    return (
      <div className="empty" role="alert">
        <strong>Couldn't load this data</strong>
        <p>{section.error}</p>
        <button className="btn" onClick={onRetry}>Try again</button>
      </div>
    );
  }
  if (!section.data) return <Skeleton />;
  return (
    <>
      {section.error && <p className="stale" role="alert">Showing older data. {section.error}</p>}
      {children(section.data)}
    </>
  );
}

export function Modal({ title, onClose, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el.open) el.showModal();
    // Start typing at once: focus the first field that is still empty.
    const inputs = [...el.querySelectorAll("form input")];
    (inputs.find((i) => !i.value) || inputs[0])?.focus();
    return () => el.close();
  }, []);
  return (
    <dialog ref={ref} className="modal" aria-label={title}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === ref.current && onClose()}>
      <div className="modal-body">
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><Icon name="close" /></button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

// Text input with suggestions from the backend. suggest(term) -> [{ value, label }]
function SuggestInput({ suggest, value, ...input }) {
  const [options, setOptions] = useState([]);
  useEffect(() => {
    let stale = false;
    const t = setTimeout(() => {
      // Suggestions are optional, so a failed lookup just shows none.
      suggest(value.trim()).then((o) => { if (!stale) setOptions(o); }).catch(() => {});
    }, 200);
    return () => { stale = true; clearTimeout(t); };
  }, [suggest, value]);
  const id = `${input.name}-options`;
  const match = options.find((o) => o.value === value.trim());
  return (
    <>
      <input {...input} value={value} list={id} />
      <datalist id={id}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</datalist>
      {match && <small className="match"><Icon name="check" size={14} />{match.label}</small>}
    </>
  );
}

// fields: [{ name, label, type, initial, hint, wide, suggest, ...input attributes }]
export function FormModal({ title, fields, submitLabel, onSubmit, onClose }) {
  const [values, setValues] = useState(() =>
    Object.fromEntries(fields.map((f) => [f.name, f.initial ?? ""]))
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = Object.fromEntries(
        fields.map((f) => [f.name, f.type === "number" ? Number(values[f.name]) : values[f.name].trim()])
      );
      await onSubmit(data);
      onClose();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit}>
        <div className="fields">
          {fields.map(({ name, label, hint, wide, initial, ...input }) => {
            const Input = input.suggest ? SuggestInput : "input";
            return (
            <label key={name} className={wide ? "wide" : ""}>
              <span>{label}</span>
              <Input {...input} name={name} value={values[name]} required autoComplete="off"
                onChange={(e) => setValues({ ...values, [name]: e.target.value })} />
              {hint && <small>{hint}</small>}
            </label>
            );
          })}
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy}>{busy ? "Saving…" : submitLabel}</button>
        </div>
      </form>
    </Modal>
  );
}
