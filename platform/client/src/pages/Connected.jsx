import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/index.js";

const GENERIC_ERROR = "Something went wrong connecting the account.";
const SITE_REQUIRED =
  "Jira needs to know which site to connect. Open Jira in Connected Apps, enter your site address (for example yourteam.atlassian.net), check it is right and connect again.";

export default function Connected() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [message, setMessage] = useState("Finishing connection…");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const status = params.get("status");
      const connectionId = params.get("connectionId");
      const error = params.get("error");

      if (status === "connected" && connectionId) {
        try {
          const { connections } = await api.connections();
          const match = connections.find((c) => c.id === connectionId);
          if (!cancelled) {
            if (match) {
              navigate(`/connected-apps/${match.connector}/accounts`, {
                replace: true,
              });
            } else {
              setMessage("Connected. Opening Connected Apps…");
              navigate("/connected-apps", { replace: true });
            }
          }
        } catch {
          if (!cancelled) {
            setMessage("Connected, but failed to refresh accounts.");
          }
        }
        return;
      }

      if (error === "access_denied") {
        if (!cancelled) setMessage("You did not approve access");
        return;
      }

      if (error === "site_required") {
        if (!cancelled) setMessage(SITE_REQUIRED);
        return;
      }

      if (!cancelled) {
        // Never echo raw query values (error codes, etc.)
        setMessage(GENERIC_ERROR);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [params, navigate]);

  return (
    <div className="page">
      <header className="page__header">
        <h1>Connection</h1>
      </header>
      <p role="status" data-testid="connected-message">
        {message}
      </p>
      <Link to="/connected-apps">Back to Connected Apps</Link>
    </div>
  );
}
