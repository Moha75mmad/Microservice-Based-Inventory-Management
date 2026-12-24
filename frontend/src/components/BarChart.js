import React, { useMemo } from "react";
import { Chart, CategoryScale, LinearScale, BarElement, Tooltip } from "chart.js";
import { Bar } from "react-chartjs-2";
import { compact, num, signed } from "../format";

Chart.register(CategoryScale, LinearScale, BarElement, Tooltip);

// colors: one CSS variable name per bar
// Horizontal bars for a single series, with the value written beside each bar.
const valueLabels = {
  id: "valueLabels",
  afterDatasetsDraw(chart, _args, opts) {
    const { ctx } = chart;
    ctx.save();
    ctx.font = `600 13px ${Chart.defaults.font.family}`;
    ctx.fillStyle = opts.color;
    ctx.textBaseline = "middle";
    chart.getDatasetMeta(0).data.forEach((bar, i) => {
      const v = chart.data.datasets[0].data[i];
      ctx.textAlign = v < 0 ? "right" : "left";
      ctx.fillText(chart.width < 420 && Math.abs(v) >= 10000 ? compact(v, opts.format === signed) : opts.format(v), bar.x + (v < 0 ? -8 : 8), bar.y);
    });
    ctx.restore();
  },
};

export default function BarChart({ labels, values, label, format = num, colors, theme }) {
  const { data, options } = useMemo(() => {
    const css = getComputedStyle(document.documentElement);
    const c = (n) => css.getPropertyValue(n).trim();
    // Leave room at the ends for the value labels.
    const lo = Math.min(0, ...values);
    const hi = Math.max(0, ...values);
    const room = (hi - lo || 1) * 0.3;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    return {
      data: {
        labels,
        datasets: [{ label, data: values, backgroundColor: colors.map(c), borderRadius: 4, maxBarThickness: 22 }],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 300 },
        interaction: { mode: "index", axis: "y", intersect: false },
        scales: {
          x: { display: false, min: lo < 0 ? lo - room : 0, max: hi + room },
          y: { grid: { display: false }, border: { color: c("--line") }, ticks: { color: c("--ink"), font: { size: 13 } } },
        },
        plugins: {
          legend: { display: false },
          tooltip: { displayColors: false, callbacks: { label: (t) => `${format(t.raw)} ${label.toLowerCase()}` } },
          valueLabels: { color: c("--ink"), format },
        },
      },
    };
    // theme is a dependency because the colours come from CSS variables
  }, [labels, values, label, format, colors, theme]);

  return (
    <div className="chart" style={{ minHeight: 36 + labels.length * 44 }}>
      <Bar data={data} options={options} plugins={[valueLabels]} role="img"
        aria-label={`${label}: ${labels.map((l, i) => `${l} ${format(values[i])}`).join(", ")}`} />
    </div>
  );
}
