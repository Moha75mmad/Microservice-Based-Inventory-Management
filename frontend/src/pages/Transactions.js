import React, { useMemo, useState } from "react";
import { api, suggestCodes } from "../api";
import DataTable from "../components/DataTable";
import Icon from "../components/icons";
import { Empty, FormModal, PageHead, Panel } from "../components/ui";
import { nowForInput, signed, toBackendTime } from "../format";

const NEWEST = { key: "id", desc: true };
const COLUMNS = [
  { key: "timestamp", label: "Time" },
  { key: "product_code", label: "Product code", render: (r) => <code>{r.product_code}</code> },
  { key: "transaction_type", label: "Type" },
  { key: "change", label: "Change", numeric: true,
    render: (r) => <span className={r.change < 0 ? "out" : "in"}>{signed(r.change)}<Icon name={r.change < 0 ? "down" : "up"} size={14} /></span> },
];

export default function Transactions({ params, version, refresh, notify }) {
  const [open, setOpen] = useState(params.has("new"));
  const fields = useMemo(() => [
    { name: "product_code", label: "Product code", type: "text", suggest: suggestCodes, initial: params.get("code") || "" },
    { name: "change", label: "Change", type: "number", step: 1, hint: "Changes the stock. Use a minus sign for units going out." },
    { name: "transaction_type", label: "Transaction type", type: "text", initial: params.get("type") || "" },
    { name: "timestamp", label: "Time", type: "datetime-local", step: 1, initial: open ? nowForInput() : "" },
  ], [open, params]);
  return (
    <>
      <PageHead title="Transactions" note="The log of every stock movement.">
        <button className="btn primary" onClick={() => setOpen(true)}><Icon name="plus" size={18} />Add transaction</button>
      </PageHead>
      <Panel className="table-page">
        <DataTable label="Transactions" columns={COLUMNS} fetchPage={api.transactions} version={version} initialSort={NEWEST}
          empty={<Empty title="No transactions yet">Adding items and placing orders records them automatically.</Empty>} />
      </Panel>
      {open && (
        <FormModal title="Add transaction" fields={fields} submitLabel="Add transaction" onClose={() => setOpen(false)}
          onSubmit={async (data) => {
            await api.addTransaction({ ...data, timestamp: toBackendTime(data.timestamp) });
            notify(`Transaction recorded for ${data.product_code}`);
            refresh();
          }} />
      )}
    </>
  );
}
