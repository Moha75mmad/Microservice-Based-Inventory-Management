import React from "react";

const paths = {
  overview: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  inventory: "M3 8l9-5 9 5v8l-9 5-9-5V8zM3 8l9 5 9-5M12 13v8",
  orders: "M6 3h12v18l-3-2-3 2-3-2-3 2V3zM9 8h6M9 12h6",
  transactions: "M4 8h15M15 4l4 4-4 4M20 16H5M9 12l-4 4 4 4",
  alerts: "M12 4l9 16H3L12 4zM12 10v4M12 17v.5",
  report: "M5 3h10l4 4v14H5V3zM9 17v-3M12 17v-6M15 17v-4",
  feedback: "M4 5h16v11H10l-5 4v-4H4V5zM8 9h8M8 12h5",
  data: "M4 6c0-4 16-4 16 0s-16 4-16 0zM4 6v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0",
  refresh: "M20 11a8 8 0 10-2 6M20 5v6h-6",
  sun: "M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19",
  moon: "M20 14A8 8 0 0110 4a8 8 0 1010 10z",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M18 6L6 18",
  search: "M11 4a7 7 0 100 14 7 7 0 000-14zM16 16l5 5",
  menu: "M4 7h16M4 12h16M4 17h16",
  up: "M12 19V5M6 11l6-6 6 6",
  down: "M12 5v14M6 13l6 6 6-6",
  previous: "M15 5l-7 7 7 7",
  next: "M9 5l7 7-7 7",
  file: "M12 16V4M7 9l5-5 5 5M4 16v4h16v-4",
  check: "M5 12l5 5 9-10",
};

export default function Icon({ name, size = 20 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  );
}
