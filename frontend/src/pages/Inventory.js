import React, { useState } from "react";
import { api } from "../api";
import DataTable from "../components/DataTable";
import Icon from "../components/icons";
import { Empty, FormModal, PageHead, Panel } from "../components/ui";
import { num, price } from "../format";

function Stock({ quantity, limit }) {
  if (quantity <= 0) return <span className="chip bad">Out of stock</span>;
  if (quantity < limit) return <span className="chip warn">Low</span>;
  return <span className="chip ok">In stock</span>;
}

// limit: the threshold the alert service uses
const columns = (limit) => [
  { key: "product_code", label: "Product code", render: (r) => <code>{r.product_code}</code> },
  { key: "name", label: "Name" },
  { key: "category", label: "Category" },
  { key: "quantity", label: "Quantity", numeric: true, render: (r) => num(r.quantity) },
  { key: "price", label: "Price", numeric: true, render: (r) => price(r.price) },
  { key: "status", label: "Status", unsortable: true, render: (r) => <Stock quantity={r.quantity} limit={limit} /> },
];

const FIELDS = [
  { name: "product_code", label: "Product code", type: "text" },
  { name: "category", label: "Category", type: "text" },
  { name: "name", label: "Name", type: "text", wide: true },
  { name: "quantity", label: "Quantity", type: "number", min: 0, step: 1 },
  { name: "price", label: "Price", type: "number", min: 0, step: "any" },
];

export default function Inventory({ params, store, version, refresh, notify }) {
  const [open, setOpen] = useState(params.has("new"));
  const cols = columns(store.alerts.data?.threshold ?? 0);
  const add = (
    <button className="btn primary" onClick={() => setOpen(true)}><Icon name="plus" size={18} />Add item</button>
  );
  return (
    <>
      <PageHead title="Inventory" note="Every product line held in the warehouse.">{add}</PageHead>
      <Panel className="table-page">
        <DataTable label="Inventory" columns={cols} fetchPage={api.inventory} version={version} initialSearch={params.get("q") || ""}
          empty={<Empty title="The warehouse is empty">Add an item, or import the sample dataset from Data tools.</Empty>} />
      </Panel>
      {open && (
        <FormModal title="Add inventory item" fields={FIELDS} submitLabel="Add item" onClose={() => setOpen(false)}
          onSubmit={async (data) => {
            await api.addItem(data);
            notify(`${data.name} added to inventory`);
            refresh();
          }} />
      )}
    </>
  );
}
