import React, { useState } from "react";
import { api } from "../api";
import Icon from "../components/icons";
import { Modal, PageHead, Panel } from "../components/ui";
import { num } from "../format";

const REASONS = [
  ["existing", "already in the inventory"],
  ["duplicate", "repeated in the file"],
  ["missing", "missing a value"],
  ["invalid", "with a wrong number"],
];

function Upload({ refresh, notify }) {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const done = await api.uploadProducts(file);
      setResult(done);
      notify(`${num(done.added)} products added from the file`);
      refresh();
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  };
  const skipped = result ? REASONS.filter(([key]) => result.skipped[key] > 0) : [];

  return (
    <Panel title="Add products from a file">
      <p className="prose">
        Choose a CSV or Excel file with the columns <code>product_code</code>, <code>name</code>, <code>quantity</code> and <code>price</code>.
        A <code>category</code> column is optional. Products you already have are not changed.
      </p>
      <form className="upload" onSubmit={submit}>
        <div className={`drop ${file ? "chosen" : ""}`}>
          <Icon name={file ? "check" : "file"} size={24} />
          <strong>{file ? file.name : "Drop a file here or click to choose"}</strong>
          <span>{file ? "Click to choose a different file" : "CSV or Excel, up to 20 MB"}</span>
          <input type="file" accept=".csv,.xlsx" aria-label="Product file" required
            onChange={(e) => { setFile(e.target.files[0] || null); setResult(null); setError(""); }} />
        </div>
        <button className="btn primary" disabled={busy || !file}>{busy ? "Uploading…" : "Upload file"}</button>
      </form>
      {result && (
        <p className="prose upload-result" role="status">
          Added {num(result.added)} of {num(result.rows)} rows.
          {skipped.length > 0 && ` Skipped: ${skipped.map(([key, text]) => `${num(result.skipped[key])} ${text}`).join(", ")}.`}
        </p>
      )}
      {error && <p className="form-error" role="alert">{error}</p>}
    </Panel>
  );
}

export default function DataTools({ refresh, notify, store, retail, clearAll }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const t = store.totals.data;

  const clear = async () => {
    setBusy(true);
    setError("");
    try {
      await clearAll();
      setConfirming(false);
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  };

  return (
    <>
      <PageHead title="Data tools" note="Add products in bulk, load sample data, or start over." />
      <Upload refresh={refresh} notify={notify} />
      <div className="grid-2">
      <Panel title="Import the Online Retail dataset">
        <p className="prose">
          Downloads about 540,000 sales rows and turns them into inventory items, orders and transactions.
          This takes several minutes. You can use the other pages while it runs, but keep this tab open.
        </p>
        <button className="btn primary" onClick={retail.start} disabled={retail.busy}>
          {retail.busy ? "Importing…" : "Load Online Retail data"}
        </button>
        {retail.busy && <div className="progress" role="status" aria-label="Import in progress" />}
        {retail.message && <p className="prose" role="status">{retail.message}</p>}
        {retail.error && <p className="form-error" role="alert">{retail.error}</p>}
      </Panel>
      <Panel title="Clear all data" className="hazard">
        <p className="prose">Deletes every inventory item, order and transaction from the database.</p>
        <button className="btn danger" onClick={() => { setError(""); setConfirming(true); }} disabled={retail.busy}>Clear all data</button>
      </Panel>
      </div>
      {confirming && (
        <Modal title="Clear all data?" onClose={() => !busy && setConfirming(false)}>
          <p className="prose">
            {t
              ? `This deletes ${num(t.total_inventory_items)} inventory items, ${num(t.total_orders)} orders and ${num(t.total_transactions)} transactions.`
              : "This deletes every inventory item, order and transaction."}{" "}
            It can't be undone.
          </p>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="modal-foot">
            <button className="btn" onClick={() => setConfirming(false)} disabled={busy}>Cancel</button>
            <button className="btn danger" onClick={clear} disabled={busy}>{busy ? "Clearing…" : "Clear all data"}</button>
          </div>
        </Modal>
      )}
    </>
  );
}
