import React, { useMemo } from "react";
import BarChart from "../components/BarChart";
import Icon from "../components/icons";
import { Empty, Loadable, OrderStatus, PageHead, Panel, StockMeter } from "../components/ui";
import { Review } from "./Feedback";
import { num, signed } from "../format";

export default function Overview({ store, load, stream, theme }) {
  const { totals, alerts, orders, movement } = store;
  const t = totals.data;
  const latest = stream.rows[stream.rows.length - 1];

  const counts = useMemo(
    // A service that is down has no total, so its bar is left out.
    () => [["Inventory items", t?.total_inventory_items, "--items"], ["Transactions", t?.total_transactions, "--moves"], ["Orders", t?.total_orders, "--orders"]]
      .filter(([, n]) => n != null),
    [t]
  );
  const countLabels = useMemo(() => counts.map(([label]) => label), [counts]);
  const countColors = useMemo(() => counts.map(([, , color]) => color), [counts]);
  const countValues = useMemo(() => counts.map(([, n]) => n), [counts]);

  // The backend sorts these by size, so the first five are the largest.
  const moved = useMemo(() => {
    const top = (movement.data || []).slice(0, 5);
    return {
      labels: top.map((m) => m.transaction_type.charAt(0).toUpperCase() + m.transaction_type.slice(1)),
      values: top.map((m) => m.units),
      colors: top.map((m) => (m.units < 0 ? "--orders" : "--items")),
    };
  }, [movement.data]);

  const tiles = [
    ["inventory", "Inventory items", t?.total_inventory_items],
    ["transactions", "Transactions", t?.total_transactions],
    ["orders", "Orders", t?.total_orders],
    ["alerts", "Low-stock alerts", alerts.data?.total],
  ];

  return (
    <>
      <PageHead title="Overview" note="What is in the warehouse and what needs attention.">
        <a className="btn" href="#/inventory?new=1"><Icon name="plus" size={18} />Add item</a>
        <a className="btn primary" href="#/orders?new=1"><Icon name="plus" size={18} />Place order</a>
      </PageHead>
      {totals.error && (
        <p className="stale" role="alert">
          Totals are unavailable. {totals.error} <button className="link" onClick={() => load("totals")}>Try again</button>
        </p>
      )}

      <div className="tiles deep">
        {tiles.map(([route, label, value]) => (
          <a key={route} href={`#/${route}`} className={`tile ${route} ${route === "alerts" && value > 0 ? "warn" : ""}`}>
            <Icon name={route} />
            <span>{label}</span>
            <strong>{num(value)}</strong>
          </a>
        ))}
      </div>

      <div className="grid-2">
        <Panel title="Records in the system">
          <Loadable section={totals} onRetry={() => load("totals")}>
            {() => <BarChart labels={countLabels} values={countValues} colors={countColors} label="Records" theme={theme} />}
          </Loadable>
        </Panel>
        <Panel title="Net units by transaction type">
          <Loadable section={movement} onRetry={() => load("movement")}>
            {() => moved.labels.length
              ? <BarChart {...moved} label="Units" format={signed} theme={theme} />
              : <Empty title="No stock has moved yet">Add an item or place an order to see movement here.</Empty>}
          </Loadable>
        </Panel>
      </div>

      <div className="grid-2">
        <Panel title="Recent orders" action={<a href="#/orders">All orders</a>}>
          <Loadable section={orders} onRetry={() => load("orders")}>
            {({ rows }) => rows.length ? (
              <ul className="list">
                {rows.map((o) => (
                  <li key={o.id}>
                    <span className="grow">{o.customer_name}</span>
                    <code>{o.product_code}</code>
                    <b>{num(o.quantity)}</b>
                    <OrderStatus status={o.status} />
                  </li>
                ))}
              </ul>
            ) : <Empty title="No orders yet">Orders you place will show up here.</Empty>}
          </Loadable>
        </Panel>
        <Panel title="Low stock" action={<a href="#/alerts">All alerts</a>}>
          <Loadable section={alerts} onRetry={() => load("alerts")}>
            {({ rows }) => rows.length ? (
              <ul className="list">
                {rows.map((a, i) => (
                  <li key={i}>
                    <span className="grow">{a.name}</span>
                    <code>{a.product_code}</code>
                    <StockMeter quantity={a.quantity} limit={alerts.data.threshold} />
                    <b>{num(a.quantity)}</b>
                  </li>
                ))}
              </ul>
            ) : <Empty title="Stock levels are fine">Items that run low are listed here.</Empty>}
          </Loadable>
        </Panel>
      </div>

      <Panel title="Latest customer feedback" action={<a href="#/feedback">Live feed</a>}>
        {latest
          ? <div key={latest.key} className="latest"><Review row={latest} /></div>
          : <Empty title={stream.error ? "The feed isn't available" : "Waiting for the first review"}>{stream.error}</Empty>}
      </Panel>
    </>
  );
}
