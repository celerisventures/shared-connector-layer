import { useEffect, useState } from "react";
import { api, ApiError } from "../api/index.js";

export default function Variables() {
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.adminVariables();
        if (!cancelled) setState({ status: "success", data });
      } catch (err) {
        if (!cancelled) {
          setState({
            status: "error",
            message:
              err instanceof ApiError
                ? err.message
                : "Failed to load variables",
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (state.status === "loading") {
    return <div className="page-status">Loading variables…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="page-status page-status--error" role="alert">
        {state.message}
      </div>
    );
  }

  const data = state.data;
  const rows = [
    { key: "APP_ENV", value: String(data.APP_ENV ?? "") },
    { key: "PUBLIC_BASE_URL", value: String(data.PUBLIC_BASE_URL ?? "") },
    {
      key: "USE_FAKE_ADAPTERS",
      value: String(Boolean(data.USE_FAKE_ADAPTERS)),
    },
    {
      key: "ALLOWED_RETURN_URLS",
      value: (data.ALLOWED_RETURN_URLS || []).join(", ") || "(none)",
    },
  ];
  const webhooks = data.WEBHOOK_URL_SET || {};

  return (
    <div className="page">
      <header className="page__header">
        <h1>Variables</h1>
        <p className="page__subtitle">
          Non-secret Connector Service configuration
        </p>
      </header>
      <table className="data-table" data-testid="variables-table">
        <thead>
          <tr>
            <th>Name</th>
            <th>Value</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <td>
                <code>{row.key}</code>
              </td>
              <td>{row.value}</td>
            </tr>
          ))}
          {Object.entries(webhooks).map(([productId, set]) => (
            <tr key={`wh-${productId}`}>
              <td>
                <code>WEBHOOK_URL_{productId.toUpperCase()}</code>
              </td>
              <td>{set ? "set" : "empty"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
