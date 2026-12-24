import React, { useEffect, useState } from "react";
import Icon from "../components/icons";
import { Empty, PageHead, Panel } from "../components/ui";

const LONG = 280;
const initials = (name) => String(name ?? "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

export function Review({ row, note }) {
  const [open, setOpen] = useState(false);
  // The dataset stores line breaks as a literal "\n".
  const text = String(row.comments ?? "").replace(/\\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  const long = text.length > LONG;
  return (
    <article className="review">
      <span className="avatar" aria-hidden="true">{initials(row.customer_name)}</span>
      <div>
      <div className="review-meta">
        <strong>{row.customer_name}</strong>
        <span className="rating" role="img" aria-label={`${row.rating} out of 5`}>
          {[1, 2, 3, 4, 5].map((n) => <svg key={n} viewBox="0 0 20 20" className={n <= row.rating ? "on" : ""}><path d="M10 1.8l2.5 5.2 5.7.8-4.1 4 1 5.7-5.1-2.7-5.1 2.7 1-5.7-4.1-4 5.7-.8z" /></svg>)}
          <b aria-hidden="true">{row.rating}/5</b>
        </span>
        <span className="category">{String(row.category ?? "").split("|").pop()}</span>
        {note && <time>{note}</time>}
      </div>
      <p>{long && !open ? `${text.slice(0, LONG).trimEnd()}…` : text}</p>
      {long && <button className="link" onClick={() => setOpen(!open)}>{open ? "Show less" : "Show more"}</button>}
      </div>
    </article>
  );
}

const FRESH_MS = 1500;

function ago(at, now) {
  const s = Math.round((now - at) / 1000);
  if (s < 10) return "Just now";
  if (s < 60) return `${Math.floor(s / 10) * 10} seconds ago`;
  const m = Math.floor(s / 60);
  return m === 1 ? "1 minute ago" : `${m} minutes ago`;
}

function FeedItem({ row, now }) {
  // Decided once, on arrival: coming back to this page must not replay the animation.
  const [fresh] = useState(() => row.at !== null && Date.now() - row.at < FRESH_MS);
  return (
    <li className={fresh ? "fresh" : ""}>
      <div>
        <Review row={row} note={row.at !== null && ago(row.at, now)} />
      </div>
    </li>
  );
}

export default function Feedback({ stream }) {
  const { rows, error, paused, setPaused } = stream;
  // While someone reads further down, the list stays still and new reviews are counted instead.
  const [held, setHeld] = useState(null);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const onScroll = () => setHeld((h) => (window.scrollY > 240 ? h || rows : null));
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [rows]);

  const shown = held && held.length ? held : rows;
  const waiting = rows.length ? rows[rows.length - 1].key - shown[shown.length - 1].key : 0;
  const toTop = () => {
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: calm ? "auto" : "smooth" });
  };

  return (
    <>
      <PageHead title="Customer feedback" note="Reviews appear one by one as they come in. The latest 20 stay on screen.">
        <span className={`live ${paused || error ? "" : "on"}`}>{paused ? "Paused" : error ? "Reconnecting" : "Live"}</span>
        <button className="btn" onClick={() => setPaused(!paused)}>{paused ? "Resume" : "Pause"}</button>
      </PageHead>
      {error && <p className="stale" role="alert">{error}</p>}
      {waiting > 0 && (
        <button className="new-reviews" onClick={toTop}>
          <Icon name="up" size={16} />
          {waiting === 1 ? "1 new review" : `${waiting} new reviews`}
        </button>
      )}
      <Panel>
        {shown.length
          ? <ul className="feed">{[...shown].reverse().map((r) => <FeedItem key={r.key} row={r} now={now} />)}</ul>
          : !error && <Empty title="Waiting for the first review">The first load downloads the dataset and can take a minute.</Empty>}
      </Panel>
    </>
  );
}
