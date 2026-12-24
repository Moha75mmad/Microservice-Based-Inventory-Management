const whole = new Intl.NumberFormat("en-US");
const money = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const num = (n) => (n === null || n === undefined ? "–" : whole.format(n));
export const price = (n) => (n === null || n === undefined ? "–" : money.format(n));
// 6224855 -> "6.2M", for places too narrow for the full number
export const compact = (n, plus) => (plus && n > 0 ? "+" : "") + new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(n).replace("-", "−");
export const signed = (n) => (n > 0 ? `+${num(n)}` : num(n).replace("-", "−"));

// The timestamp format the backend writes: YYYY-MM-DD HH:MM:SS
export function nowForInput() {
  const d = new Date();
  return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
}
export const toBackendTime = (v) => {
  const t = v.replace("T", " ");
  return t.length === 16 ? `${t}:00` : t.slice(0, 19);
};
