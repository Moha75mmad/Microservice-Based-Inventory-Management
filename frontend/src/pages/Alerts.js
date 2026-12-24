import React, { useMemo } from "react";
import { api } from "../api";
import DataTable from "../components/DataTable";
import { Empty, PageHead, Panel, StockMeter } from "../components/ui";
import { num } from "../format";

const columns = (limit) => [
  { key: "name", label: "Product" },
  { key: "product_code", label: "Product code", render: (r) => <code>{r.product_code}</code> },
  { key: "quantity", label: "Units left", numeric: true, render: (r) => <span className="left"><StockMeter quantity={r.quantity} limit={limit} />{num(r.quantity)}</span> },
  { key: "restock", label: "Restock", hideLabel: true, unsortable: true,
    render: (r) => <a className="btn small" href={`#/transactions?${new URLSearchParams({ new: 1, code: r.product_code, type: "Restock" })}`}
      aria-label={`Restock ${r.name}`}>Restock</a> },
];

export default function Alerts({ store, version }) {
  const limit = store.alerts.data?.threshold;
  const cols = useMemo(() => columns(limit), [limit]);
  return (
    <>
      <PageHead title="Alerts" note={limit ? `Products with fewer than ${limit} units left.` : "Products that are running out."} />
      <Panel className="table-page">
        <DataTable label="Alerts" columns={cols} fetchPage={api.alerts} version={version}
          empty={<Empty title="Stock levels are fine">Nothing is running low right now.</Empty>} />
      </Panel>
    </>
  );
}
