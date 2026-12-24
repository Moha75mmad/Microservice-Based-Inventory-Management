import React, { useState } from "react";
import { api, suggestCodes } from "../api";
import DataTable from "../components/DataTable";
import Icon from "../components/icons";
import { Empty, FormModal, OrderStatus, PageHead, Panel } from "../components/ui";
import { num } from "../format";

const NEWEST = { key: "id", desc: true };
const COLUMNS = [
  { key: "id", label: "Order", render: (r) => `#${r.id}` },
  { key: "customer_name", label: "Customer" },
  { key: "product_code", label: "Product code", render: (r) => <code>{r.product_code}</code> },
  { key: "quantity", label: "Quantity", numeric: true, render: (r) => num(r.quantity) },
  { key: "status", label: "Status", render: (r) => <OrderStatus status={r.status} /> },
];
const FIELDS = [
  { name: "customer_name", label: "Customer name", type: "text", wide: true },
  { name: "product_code", label: "Product code", type: "text", suggest: suggestCodes },
  { name: "quantity", label: "Quantity", type: "number", min: 1, step: 1, initial: "1" },
];

export default function Orders({ params, version, refresh, notify }) {
  const [open, setOpen] = useState(params.has("new"));
  return (
    <>
      <PageHead title="Orders" note="Placing an order takes the units out of stock.">
        <button className="btn primary" onClick={() => setOpen(true)}><Icon name="plus" size={18} />Place order</button>
      </PageHead>
      <Panel className="table-page">
        <DataTable label="Orders" columns={COLUMNS} fetchPage={api.orders} version={version} initialSort={NEWEST}
          empty={<Empty title="No orders yet">Place the first order to see it here.</Empty>} />
      </Panel>
      {open && (
        <FormModal title="Place new order" fields={FIELDS} submitLabel="Place order" onClose={() => setOpen(false)}
          onSubmit={async (data) => {
            await api.placeOrder(data);
            notify(`Order placed for ${data.customer_name}`);
            refresh();
          }} />
      )}
    </>
  );
}
