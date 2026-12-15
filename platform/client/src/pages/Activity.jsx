import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/index.js";
import { formatEventLine } from "./formatEvent.js";

const POLL_MS = 5000;

export default function Activity() {
  const [events, setEvents] = useState([]);
  const [nextBefore, setNextBefore] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  const mergeEvents = useCallback((incoming, { append }) => {
    setEvents((prev) => {
      const uniqueIncoming = [];
      const seenIncoming = new Set();
      for (const ev of incoming || []) {
        if (seenIncoming.has(ev.id)) continue;
        uniqueIncoming.push(ev);
        seenIncoming.add(ev.id);
      }
      if (!append) {
        const rest = prev.filter((e) => !seenIncoming.has(e.id));
        return [...uniqueIncoming, ...rest];
      }
      const seenPrev = new Set(prev.map((e) => e.id));
      return [
        ...prev,
        ...uniqueIncoming.filter((e) => !seenPrev.has(e.id)),
      ];
    });
  }, []);

  const load = useCallback(
    async (before, { silent } = {}) => {
      if (!silent) setError("");
      try {
        const data = await api.events({ before, limit: 20 });
        if (!before) {
          mergeEvents(data.events || [], { append: false });
          setNextBefore(data.nextBefore);
        } else {
          mergeEvents(data.events || [], { append: true });
          setNextBefore(data.nextBefore);
        }
        setStatus("success");
      } catch (err) {
        if (!silent) {
          setStatus("error");
          setError(
            err instanceof ApiError ? err.message : "Failed to load events",
          );
        }
      }
    },
    [mergeEvents],
  );

  useEffect(() => {
    load(undefined);
  }, [load]);

  useEffect(() => {
    let timer;
    function tick() {
      if (document.visibilityState !== "visible") return;
      load(undefined, { silent: true });
    }
    function onVisibility() {
      if (document.visibilityState === "visible") tick();
    }
    timer = setInterval(tick, POLL_MS);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [load]);

  if (status === "loading") {
    return <div className="page-status">Loading activity…</div>;
  }

  return (
    <div className="page">
      <header className="page__header">
        <nav className="page__crumb" aria-label="Breadcrumb">
          <Link to="/connected-apps">
            <span className="page__crumb-chevron" aria-hidden="true">
              ←
            </span>
            Connected Apps
          </Link>
        </nav>
        <h1>Activity</h1>
        <p className="page__subtitle">Incoming connector events</p>
      </header>
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {events.length === 0 ? (
        <div className="empty-state">No events yet.</div>
      ) : (
        <ul className="event-list" data-testid="event-list">
          {events.map((ev) => (
            <li key={ev.id} className="event-list__item" data-event-id={ev.id}>
              <div className="event-list__line">{formatEventLine(ev)}</div>
              <div className="event-list__meta">
                {ev.connector} · {ev.createdAt}
              </div>
            </li>
          ))}
        </ul>
      )}
      {nextBefore ? (
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => load(nextBefore)}
        >
          Load more
        </button>
      ) : null}
    </div>
  );
}
