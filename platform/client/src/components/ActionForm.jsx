import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "../api/errors.js";
import { ConfirmDialog } from "./ConfirmDialog.jsx";
import { ErrorNotice } from "./ErrorNotice.jsx";
import { ResultView } from "./ResultView.jsx";
import {
  buildPayload,
  confirmMessage,
  eventResultToFormValues,
  isDestructiveWrite,
  payloadFingerprint,
  readFileAsBase64,
  triggerDownload,
} from "./payload.js";

export function ActionForm({
  connectionId,
  actions = [],
  runAction,
  onReconnect,
}) {
  const [actionName, setActionName] = useState(actions[0]?.name || "");
  const [values, setValues] = useState({});
  const [localError, setLocalError] = useState("");
  const [apiError, setApiError] = useState(null);
  const [result, setResult] = useState(null);
  const [running, setRunning] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [pendingPayload, setPendingPayload] = useState(null);
  const idempotencyRef = useRef({ key: null, fingerprint: null });

  const action = useMemo(
    () => actions.find((a) => a.name === actionName) || null,
    [actions, actionName],
  );

  useEffect(() => {
    if (!actions.length) return;
    if (!actions.some((a) => a.name === actionName)) {
      setActionName(actions[0].name);
    }
  }, [actions, actionName]);

  function resetIdempotency() {
    idempotencyRef.current = { key: null, fingerprint: null };
  }

  function setField(name, value) {
    setValues((prev) => ({ ...prev, [name]: value }));
    resetIdempotency();
    setApiError(null);
  }

  function missingRequired(fields, payload) {
    return (fields || []).some(
      (f) => f.required && (payload[f.name] === undefined || payload[f.name] === ""),
    );
  }

  async function loadEventForUpdate() {
    if (!connectionId || !runAction) return;
    const eventId = values.eventId;
    if (!eventId) {
      setLocalError("Enter eventId to load the event first");
      return;
    }
    setLocalError("");
    setRunning(true);
    try {
      const data = await runAction(
        connectionId,
        "calendar.getEvent",
        {
          eventId,
          ...(values.calendarId ? { calendarId: values.calendarId } : {}),
        },
      );
      const filled = eventResultToFormValues(data.result);
      setValues((prev) => ({ ...prev, ...filled }));
      resetIdempotency();
    } catch (err) {
      setApiError(err);
    } finally {
      setRunning(false);
    }
  }

  async function execute(payload) {
    if (!connectionId || !action) return;
    setRunning(true);
    setLocalError("");
    setApiError(null);
    setResult(null);

    const fingerprint = payloadFingerprint(payload);
    let key;
    if (action.writes) {
      if (
        idempotencyRef.current.key &&
        idempotencyRef.current.fingerprint === fingerprint
      ) {
        key = idempotencyRef.current.key;
      } else {
        key = crypto.randomUUID();
        idempotencyRef.current = { key, fingerprint };
      }
    }

    try {
      const data = await runAction(connectionId, action.name, payload, key);
      const next = data.result;
      if (action.name === "drive.download") {
        triggerDownload(next);
        setResult({ downloaded: true, name: next?.name, id: next?.id });
      } else {
        setResult(next);
      }
      if (action.writes) {
        resetIdempotency();
      }
    } catch (err) {
      setApiError(err);
      if (!(err instanceof ApiError && err.code === "REQUEST_IN_PROGRESS")) {
        resetIdempotency();
      }
    } finally {
      setRunning(false);
      setConfirmOpen(false);
      setPendingPayload(null);
    }
  }

  function onSubmit(e) {
    e.preventDefault();
    if (!action || action.enabled === false) return;
    setLocalError("");
    setApiError(null);

    const payload = buildPayload(action.fields, values);
    if (missingRequired(action.fields, payload)) {
      setLocalError("Fill in all required fields");
      return;
    }

    if (action.writes) {
      setPendingPayload(payload);
      setConfirmOpen(true);
      return;
    }

    execute(payload);
  }

  async function onFileChange(fieldName, file) {
    if (!file) return;
    setLocalError("");
    try {
      const parsed = await readFileAsBase64(file);
      setValues((prev) => ({
        ...prev,
        name: prev.name || parsed.name,
        mimeType: prev.mimeType || parsed.mimeType,
        [fieldName]: parsed.contentBase64,
      }));
      resetIdempotency();
    } catch (err) {
      setLocalError(err.message || "File rejected");
    }
  }

  function onNextPage() {
    const token = result?.next_page_token;
    if (!token) return;
    setValues((prev) => ({ ...prev, pageToken: token }));
    resetIdempotency();
    const payload = buildPayload(action.fields, {
      ...values,
      pageToken: token,
    });
    execute(payload);
  }

  const confirmText = pendingPayload
    ? confirmMessage(actionName, pendingPayload)
    : "";

  return (
    <div className="action-form-wrap">
      <form className="action-form" onSubmit={onSubmit} noValidate>
        <label>
          Action
          <select
            value={actionName}
            onChange={(e) => {
              setActionName(e.target.value);
              setValues({});
              setResult(null);
              setApiError(null);
              setLocalError("");
              resetIdempotency();
            }}
            data-testid="action-select"
          >
            {actions.map((a) => (
              <option key={a.name} value={a.name}>
                {a.name}
                {a.enabled === false ? " (Not enabled)" : ""}
                {a.writes ? " · write" : ""}
              </option>
            ))}
          </select>
        </label>

        {actionName === "calendar.updateEvent" ? (
          <button
            type="button"
            className="btn btn--ghost"
            onClick={loadEventForUpdate}
            disabled={running}
            data-testid="load-event"
          >
            Load event
          </button>
        ) : null}

        {(action?.fields || []).map((field) => (
          <label key={field.name}>
            {field.name}
            {field.required ? " *" : ""}
            {field.type === "boolean" ? (
              <input
                type="checkbox"
                checked={Boolean(values[field.name])}
                onChange={(e) => setField(field.name, e.target.checked)}
                data-testid={`field-${field.name}`}
              />
            ) : field.type === "longtext" ? (
              <textarea
                value={values[field.name] || ""}
                onChange={(e) => setField(field.name, e.target.value)}
                data-testid={`field-${field.name}`}
              />
            ) : field.type === "file" ? (
              <input
                type="file"
                onChange={(e) => onFileChange(field.name, e.target.files?.[0])}
                data-testid={`field-${field.name}`}
              />
            ) : (
              <input
                type={
                  field.type === "number"
                    ? "number"
                    : field.type === "datetime"
                      ? "text"
                      : "text"
                }
                value={
                  values[field.name] === undefined || values[field.name] === null
                    ? ""
                    : String(values[field.name])
                }
                onChange={(e) =>
                  setField(
                    field.name,
                    field.type === "number"
                      ? e.target.value === ""
                        ? ""
                        : e.target.value
                      : e.target.value,
                  )
                }
                placeholder={
                  field.type === "list" ? "comma,separated,values" : ""
                }
                data-testid={`field-${field.name}`}
              />
            )}
          </label>
        ))}

        {localError ? (
          <p className="form-error" role="alert">
            {localError}
          </p>
        ) : null}

        <button
          type="submit"
          className="btn btn--primary"
          disabled={running || !action || action.enabled === false}
          data-testid="run-action"
        >
          {running ? "Running…" : "Run"}
        </button>
      </form>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirm action"
        message={confirmText}
        confirmLabel="Confirm"
        danger={isDestructiveWrite(actionName)}
        onCancel={() => {
          setConfirmOpen(false);
          setPendingPayload(null);
        }}
        onConfirm={() => execute(pendingPayload)}
      />

      <ErrorNotice
        error={apiError}
        onRetry={
          apiError instanceof ApiError && apiError.code === "REQUEST_IN_PROGRESS"
            ? () => {
                const payload =
                  pendingPayload || buildPayload(action?.fields, values);
                execute(payload);
              }
            : undefined
        }
        onReconnect={onReconnect}
      />

      {result ? (
        <section className="panel">
          <h2>Result</h2>
          <ResultView result={result} />
          {result.next_page_token ? (
            <button
              type="button"
              className="btn btn--primary"
              onClick={onNextPage}
              data-testid="next-page"
            >
              Next page
            </button>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
