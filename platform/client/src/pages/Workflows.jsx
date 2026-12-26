import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/index.js";
import { ConfirmDialog } from "../components/ConfirmDialog.jsx";
import { ErrorNotice } from "../components/ErrorNotice.jsx";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** "just now", "5 min ago", "3 h ago", "2 days ago", else a date. */
export function timeAgo(iso, now = Date.now()) {
  if (!iso) return "";
  const at = new Date(iso).getTime();
  if (Number.isNaN(at)) return "";
  const diff = Math.max(0, now - at);
  if (diff < MINUTE) return "just now";
  if (diff < HOUR) return `${Math.floor(diff / MINUTE)} min ago`;
  if (diff < DAY) return `${Math.floor(diff / HOUR)} h ago`;
  const days = Math.floor(diff / DAY);
  if (days < 7) return `${days} day${days === 1 ? "" : "s"} ago`;
  return new Date(at).toLocaleDateString();
}

function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function LastRun({ run }) {
  if (!run) return <span className="badge badge--soon">Never run</span>;
  const label = { done: "Last run passed", failed: "Last run failed", running: "Running" }[run.status];
  const tone = { done: "badge--ok", failed: "badge--fail", running: "badge--warn" }[run.status];
  return (
    <span className={`badge ${tone ?? "badge--soon"}`} title={run.startedAt ?? ""}>
      {label ?? run.status}
      {run.startedAt ? ` · ${timeAgo(run.startedAt)}` : ""}
    </span>
  );
}

function FlowIllustration() {
  return (
    <svg viewBox="0 0 220 80" width="220" height="80" aria-hidden="true" className="workflows-empty__art">
      <rect x="4" y="26" width="52" height="28" rx="8" className="art-node art-node--trigger" />
      <path d="M56 40h28" className="art-edge" />
      <rect x="84" y="26" width="52" height="28" rx="8" className="art-node" />
      <path d="M136 40c14 0 14-22 28-22M136 40c14 0 14 22 28 22" className="art-edge" />
      <rect x="164" y="6" width="52" height="24" rx="8" className="art-node" />
      <rect x="164" y="50" width="52" height="24" rx="8" className="art-node art-node--end" />
    </svg>
  );
}

export default function Workflows() {
  const navigate = useNavigate();
  const [flows, setFlows] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [pendingDelete, setPendingDelete] = useState(null);
  const [query, setQuery] = useState("");

  async function load() {
    const data = await api.listFlows();
    setFlows(data.flows || []);
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.listFlows();
        if (!cancelled) setFlows(data.flows || []);
      } catch (err) {
        if (!cancelled) {
          setError(err);
          setFlows([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!flows || !q) return flows ?? [];
    return flows.filter((flow) => flow.name.toLowerCase().includes(q));
  }, [flows, query]);

  // A new workflow always starts blank: just the trigger. Steps are added
  // in the editor.
  async function onCreate() {
    setBusy(true);
    setError(null);
    try {
      const data = await api.createFlow({ templateId: "blank" });
      navigate(`/workflows/${data.flow.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function onDuplicate(flow) {
    setBusy(true);
    setError(null);
    try {
      const { flow: full } = await api.getFlow(flow.id);
      await api.createFlow({
        name: `${full.name} (copy)`.slice(0, 100),
        nodes: full.nodes,
        edges: full.edges,
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err : new Error("Failed to duplicate workflow"));
    } finally {
      setBusy(false);
    }
  }

  async function onConfirmDelete() {
    const flow = pendingDelete;
    setPendingDelete(null);
    setBusy(true);
    setError(null);
    try {
      await api.deleteFlow(flow.id);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err : new Error("Failed to delete workflow"));
    } finally {
      setBusy(false);
    }
  }

  if (flows === null) {
    return <div className="page-status">Loading workflows…</div>;
  }

  const newButton = (
    <button
      type="button"
      className="btn btn--primary"
      disabled={busy}
      onClick={onCreate}
    >
      <span aria-hidden="true" className="btn__plus">+</span>
      New workflow
    </button>
  );

  return (
    <div className="page workflows">
      <header className="page__header workflows__header">
        <div>
          <h1>Workflows</h1>
          <p className="page__subtitle">
            Decide what happens when an email arrives: check it, reply, or let it be.
          </p>
        </div>
        {flows.length > 0 ? newButton : null}
      </header>

      <ErrorNotice error={error} />

      {pendingDelete !== null ? (
        <div className="modal-backdrop">
          <ConfirmDialog
            open
            title="Delete workflow"
            message={`Delete "${pendingDelete?.name}" and its run history? This cannot be undone.`}
            confirmLabel="Delete workflow"
            danger
            onConfirm={onConfirmDelete}
            onCancel={() => setPendingDelete(null)}
          />
        </div>
      ) : null}

      {flows.length === 0 ? (
        <section className="workflows-empty" data-testid="workflows-list">
          <FlowIllustration />
          <h2>No workflows yet</h2>
          <p>
            A workflow starts when a new email arrives, checks it against your rules and replies
            for you. Start with a blank canvas and add the steps you need.
          </p>
          {newButton}
        </section>
      ) : (
        <>
          <div className="workflows__toolbar">
            <input
              type="search"
              className="workflows__search"
              placeholder="Search workflows"
              aria-label="Search workflows"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <span className="workflows__count">{plural(flows.length, "workflow")}</span>
          </div>

          {visible.length === 0 ? (
            <p className="empty-state">No workflows match “{query}”.</p>
          ) : (
            <ul className="workflow-grid" data-testid="workflows-list">
              {visible.map((flow) => (
                <li key={flow.id} className="workflow-card" data-testid="workflow-row">
                  <Link to={`/workflows/${flow.id}`} className="workflow-card__main">
                    <span className="workflow-card__icon" aria-hidden="true">
                      <svg viewBox="0 0 24 24" width="18" height="18">
                        <rect x="3" y="5" width="18" height="14" rx="2" fill="none" stroke="currentColor" strokeWidth="1.8" />
                        <path d="M3.5 6.5 12 13l8.5-6.5" fill="none" stroke="currentColor" strokeWidth="1.8" />
                      </svg>
                    </span>
                    <span className="workflow-card__title">
                      <strong>{flow.name}</strong>
                      <span className="workflow-card__meta">
                        New email
                        {typeof flow.nodeCount === "number" ? ` · ${plural(flow.nodeCount, "step")}` : ""}
                        {typeof flow.actionCount === "number" ? ` · ${plural(flow.actionCount, "action")}` : ""}
                      </span>
                    </span>
                  </Link>
                  <div className="workflow-card__status">
                    <LastRun run={flow.lastRun} />
                    {flow.runCount ? (
                      <span className="workflow-card__runs">{plural(flow.runCount, "run")}</span>
                    ) : null}
                  </div>
                  <footer className="workflow-card__footer">
                    <span className="workflow-card__updated" title={flow.updatedAt ?? ""}>
                      Updated {timeAgo(flow.updatedAt)}
                    </span>
                    <span className="workflow-card__actions">
                      <Link to={`/workflows/${flow.id}`} className="btn btn--small">
                        Open
                      </Link>
                      <button
                        type="button"
                        className="btn btn--small btn--ghost"
                        disabled={busy}
                        onClick={() => onDuplicate(flow)}
                      >
                        Duplicate
                      </button>
                      <button
                        type="button"
                        className="btn btn--small btn--ghost btn--danger-text"
                        disabled={busy}
                        onClick={() => setPendingDelete(flow)}
                      >
                        Delete
                      </button>
                    </span>
                  </footer>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

    </div>
  );
}
