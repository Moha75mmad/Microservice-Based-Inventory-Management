import React, { useCallback, useEffect, useState } from "react";
import { api, reportChart } from "../api";
import DataTable from "../components/DataTable";
import { Empty, Loadable, PageHead, Panel } from "../components/ui";
import { num, price } from "../format";

const LOW_COLUMNS = [
  { key: "name", label: "Product" },
  { key: "product_code", label: "Product code", render: (r) => <code>{r.product_code}</code> },
  { key: "category", label: "Category" },
  { key: "quantity", label: "Units left", numeric: true, render: (r) => num(r.quantity) },
];

export default function Report({ version, theme }) {
  const [report, setReport] = useState({ data: null, error: "" });
  const [chartFailed, setChartFailed] = useState(false);
  const chart = `${reportChart(theme)}&v=${version}`;

  const load = useCallback(() => {
    let stale = false;
    setChartFailed(false);
    api.report()
      .then((data) => !stale && setReport({ data, error: "" }))
      .catch((err) => !stale && setReport((r) => ({ ...r, error: err.message })));
    return () => { stale = true; };
  }, []);
  useEffect(load, [load, version, theme]);

  const limit = report.data?.low_stock_threshold;
  const t = report.data?.totals;

  return (
    <>
      <PageHead title="Report" note="Stock value and shortages for each category.">
        <a className="btn" href={reportChart("light")} target="_blank" rel="noreferrer">Open chart image</a>
      </PageHead>

      <div className="tiles">
        {[
          ["Products", num(t?.products)],
          ["Units in stock", num(t?.units)],
          ["Stock value", t ? num(Math.round(t.value)) : num()],
          [limit ? `Fewer than ${limit} units` : "Low stock", num(t?.low_stock)],
        ].map(([label, value]) => (
          <div key={label} className="tile"><span>{label}</span><strong>{value}</strong></div>
        ))}
      </div>

      <Panel title="By category">
        {chartFailed
          ? <Empty title="Couldn't draw the chart">The inventory service did not return an image. Refresh the data to try again.</Empty>
          : <img className="report-chart" src={chart} onError={() => setChartFailed(true)}
              alt="Bar charts of stock value and low-stock products per category. The table below has the same numbers." />}
      </Panel>

      <Panel title="Category figures">
        <Loadable section={report} onRetry={load}>
          {({ categories }) => categories.length ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th><span>Category</span></th>
                    <th className="n"><span>Products</span></th>
                    <th className="n"><span>Units</span></th>
                    <th className="n"><span>Stock value</span></th>
                    <th className="n"><span>Low stock</span></th>
                    <th className="n"><span>Share low</span></th>
                  </tr>
                </thead>
                <tbody>
                  {categories.map((c) => (
                    <tr key={c.category}>
                      <td>{c.category}</td>
                      <td className="n">{num(c.products)}</td>
                      <td className="n">{num(c.units)}</td>
                      <td className="n">{price(c.value)}</td>
                      <td className="n">{num(c.low_stock)}</td>
                      <td className="n">{c.low_stock_percent}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty title="No inventory yet">Add an item to see its category here.</Empty>}
        </Loadable>
      </Panel>

      <Panel title={limit ? `Products with fewer than ${limit} units` : "Low stock"}>
        <DataTable label="Low stock" columns={LOW_COLUMNS} fetchPage={api.lowStock} version={version}
          empty={<Empty title="Nothing is running low">Every product has enough stock.</Empty>} />
      </Panel>
    </>
  );
}
