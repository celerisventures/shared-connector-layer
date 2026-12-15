import { useEffect, useState } from "react";
import { api, ApiError } from "../api/index.js";

export default function Credentials() {
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.adminIntegrations();
        if (!cancelled) setState({ status: "success", data });
      } catch (err) {
        if (!cancelled) {
          setState({
            status: "error",
            message:
              err instanceof ApiError
                ? err.message
                : "Failed to load credentials",
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (state.status === "loading") {
    return <div className="page-status">Loading credentials…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="page-status page-status--error" role="alert">
        {state.message}
      </div>
    );
  }

  const integrations = state.data.integrations || [];

  return (
    <div className="page">
      <header className="page__header">
        <h1>Credentials</h1>
        <p className="page__subtitle">
          Shared OAuth / app credentials on the Connector Service (status only)
        </p>
      </header>
      <ul className="status-list" data-testid="credentials-list">
        {integrations.map((item) => (
          <li key={item.id} className="status-list__item" data-integration={item.id}>
            <span className="status-list__name">{item.id}</span>
            <span
              className={
                item.configured
                  ? "badge badge--ok"
                  : "badge badge--soon"
              }
            >
              {item.configured ? "Configured" : "Not configured"}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
