import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/index.js";
import { ConfirmDialog } from "../components/ConfirmDialog.jsx";
import { ErrorNotice } from "../components/ErrorNotice.jsx";

const TEMPLATE_ID = "email-triage-keywords";

export default function Workflows() {
  const navigate = useNavigate();
  const [flows, setFlows] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [pendingDelete, setPendingDelete] = useState(null);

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

  async function onNewFromTemplate() {
    setBusy(true);
    setError(null);
    try {
      const data = await api.createFlow({ templateId: TEMPLATE_ID });
      navigate(`/workflows/${data.flow.id}`);
    } catch (err) {
      setError(err);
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

  return (
    <div className="page">
      <header className="page__header">
        <h1>Workflows</h1>
        <p className="page__subtitle">
          Drag boxes onto a canvas to decide what happens when an email arrives.
        </p>
      </header>
      <ErrorNotice error={error} />
      <div className="panel__row">
        <button
          type="button"
          className="btn btn--primary"
          disabled={busy}
          onClick={onNewFromTemplate}
        >
          New from template
        </button>
      </div>
      <ul className="status-list" data-testid="workflows-list">
        {flows.length === 0 ? (
          <li className="empty-state">No workflows yet. Start from the template.</li>
        ) : (
          flows.map((flow) => (
            <li key={flow.id} className="status-list__item" data-testid="workflow-row">
              <div>
                <Link to={`/workflows/${flow.id}`}>
                  <strong>{flow.name}</strong>
                </Link>
                <div className="status-list__meta">Updated {flow.updatedAt}</div>
              </div>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => setPendingDelete(flow)}
              >
                Delete
              </button>
            </li>
          ))
        )}
      </ul>
      <ConfirmDialog
        open={pendingDelete !== null}
        title="Delete workflow"
        message={`Delete "${pendingDelete?.name}" and its run history? This cannot be undone.`}
        confirmLabel="Delete workflow"
        danger
        onConfirm={onConfirmDelete}
        onCancel={() => setPendingDelete(null)}
      />
    </div>
  );
}
