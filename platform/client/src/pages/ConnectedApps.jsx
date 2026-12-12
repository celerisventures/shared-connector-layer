import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/index.js";
import { toolMeta } from "../tools/meta.js";
import ToolIcon from "../tools/ToolIcon.jsx";

export default function ConnectedApps() {
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.adminUsage();
        if (!cancelled) setState({ status: "success", data });
      } catch (err) {
        if (!cancelled) {
          setState({
            status: "error",
            message:
              err instanceof ApiError ? err.message : "Failed to load usage",
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (state.status === "loading") {
    return <div className="page-status">Loading tools…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="page-status page-status--error" role="alert">
        {state.message}
      </div>
    );
  }

  const connectors = state.data.connectors || [];

  return (
    <div className="page">
      <header className="page__header">
        <h1>Connected Apps</h1>
        <p className="page__subtitle">
          Open a tool to see which products are connected
        </p>
      </header>
      {connectors.length === 0 ? (
        <div className="empty-state">No tools available.</div>
      ) : (
        <div className="tool-grid">
          {connectors.map((tool) => {
            const meta = toolMeta(tool.id);
            const products = tool.products || [];
            const connected = products.reduce(
              (sum, p) => sum + (p.connectedCount || 0),
              0,
            );
            const attention = products.reduce(
              (sum, p) => sum + (p.needsAttentionCount || 0),
              0,
            );
            let summary = "No products connected";
            if (products.length > 0) {
              const parts = [
                `${products.length} product${products.length === 1 ? "" : "s"}`,
              ];
              if (connected > 0) parts.push(`${connected} connected`);
              if (attention > 0) parts.push(`${attention} need attention`);
              summary = parts.join(" · ");
            }
            return (
              <Link
                key={tool.id}
                to={`/connected-apps/${encodeURIComponent(tool.id)}`}
                className="tool-card tool-card--link"
                data-tool={tool.id}
              >
                <div className="tool-card__icon" aria-hidden="true">
                  <ToolIcon id={tool.id} />
                </div>
                <h2 className="tool-card__title">{tool.name || meta.name}</h2>
                <p className="tool-card__kind">{meta.kind}</p>
                <p className="tool-card__summary">{summary}</p>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
