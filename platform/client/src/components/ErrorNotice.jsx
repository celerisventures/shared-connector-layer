import { ApiError } from "../api/errors.js";

const OUTCOME_UNKNOWN_TEXT =
  "It may have happened already. Check in the app before trying again.";

export function ErrorNotice({ error, onRetry, onReconnect }) {
  if (!error) return null;

  const code = error instanceof ApiError ? error.code : error.code;
  const message =
    error instanceof ApiError ? error.message : error.message || String(error);

  if (code === "OUTCOME_UNKNOWN") {
    return (
      <div className="error-notice" role="alert" data-code={code}>
        <p>{OUTCOME_UNKNOWN_TEXT}</p>
      </div>
    );
  }

  if (code === "NEEDS_RECONNECT") {
    return (
      <div className="error-notice" role="alert" data-code={code}>
        <p>{message || "This account needs to be reconnected."}</p>
        {onReconnect ? (
          <button type="button" className="btn btn--primary" onClick={onReconnect}>
            Reconnect
          </button>
        ) : null}
      </div>
    );
  }

  if (code === "CONNECTOR_UNREACHABLE") {
    return (
      <div className="error-notice" role="alert" data-code={code}>
        <p>{message || "Connector service is not reachable."}</p>
      </div>
    );
  }

  if (code === "REQUEST_IN_PROGRESS" && onRetry) {
    return (
      <div className="error-notice" role="alert" data-code={code}>
        <p>{message || "Request is still in progress."}</p>
        <button type="button" className="btn btn--primary" onClick={onRetry}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="error-notice" role="alert" data-code={code || "error"}>
      <p>{message}</p>
      {onRetry ? (
        <button type="button" className="btn btn--primary" onClick={onRetry}>
          Retry
        </button>
      ) : null}
    </div>
  );
}
