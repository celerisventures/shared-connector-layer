import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api/index.js";
import { toolMeta } from "../tools/meta.js";
import ToolIcon from "../tools/ToolIcon.jsx";
import { productName } from "../tools/productName.js";

export default function ToolProducts() {
  const { connector } = useParams();
  const meta = toolMeta(connector);
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.adminUsage();
        const tool = (data.connectors || []).find((c) => c.id === connector);
        if (!cancelled) {
          setState({
            status: "success",
            tool: tool || {
              id: connector,
              name: meta.name,
              products: [],
            },
          });
        }
      } catch (err) {
        if (!cancelled) {
          setState({
            status: "error",
            message:
              err instanceof ApiError
                ? err.message
                : "Failed to load products",
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [connector, meta.name]);

  if (state.status === "loading") {
    return <div className="page-status">Loading…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="page-status page-status--error" role="alert">
        {state.message}
      </div>
    );
  }

  const tool = state.tool;
  const products = tool.products || [];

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
        <div className="page__title-row">
          <div className="tool-card__icon" aria-hidden="true">
            <ToolIcon id={connector} />
          </div>
          <h1>{tool.name || meta.name}</h1>
        </div>
        <p className="page__subtitle">
          Products with connected accounts for this tool (no tenant detail)
        </p>
        <Link
          className="btn btn--primary"
          to={`/connected-apps/${encodeURIComponent(connector)}/accounts`}
        >
          Manage your accounts
        </Link>
      </header>
      {products.length === 0 ? (
        <div className="empty-state" data-testid="no-products">
          No products connected
        </div>
      ) : (
        <ul className="status-list" data-testid="product-list">
          {products.map((p) => {
            const connected = p.connectedCount || 0;
            const attention = p.needsAttentionCount || 0;
            return (
              <li key={p.id} className="status-list__item" data-product={p.id}>
                <div>
                  <span className="status-list__name">{productName(p.id)}</span>
                  <div className="status-list__meta">
                    Product on Connector Service
                  </div>
                </div>
                <div className="status-list__badges">
                  {connected > 0 ? (
                    <span className="badge badge--ok">
                      {connected} connected
                    </span>
                  ) : null}
                  {attention > 0 ? (
                    <span className="badge badge--warn">
                      {attention} need attention
                    </span>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
