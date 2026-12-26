import { ApiError } from "../respond.js";

const DEFAULT_TIMEOUT_MS = 15_000;

function redact(secret, text) {
  if (!secret) return String(text ?? "");
  return String(text ?? "").split(secret).join("[redacted]");
}

/**
 * HTTP client for the Connector Service.
 * Never retries writes: a timed-out write may already have happened.
 */
export function createConnectorClient({
  baseUrl,
  secret,
  timeoutMs = DEFAULT_TIMEOUT_MS,
  fetchImpl = globalThis.fetch,
} = {}) {
  const root = String(baseUrl || "").replace(/\/+$/, "");

  async function callService(
    method,
    path,
    { body, idempotencyKey, write = false, timeoutMs: callTimeoutMs } = {},
  ) {
    if (!secret) {
      throw new ApiError(
        "CONNECTOR_UNREACHABLE",
        "Connector service is not configured",
        503,
        false,
      );
    }

    const headers = {
      Authorization: `Bearer ${secret}`,
      Accept: "application/json",
    };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;

    let res;
    try {
      res = await fetchImpl(`${root}${path}`, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: AbortSignal.timeout(callTimeoutMs ?? timeoutMs),
      });
    } catch (err) {
      const timedOut =
        err?.name === "TimeoutError" ||
        err?.name === "AbortError" ||
        err?.code === "ABORT_ERR";
      if (timedOut && write) {
        throw new ApiError(
          "OUTCOME_UNKNOWN",
          "The connector service did not answer in time. It may have happened already.",
          502,
          false,
        );
      }
      throw new ApiError(
        "CONNECTOR_UNREACHABLE",
        "Connector service is not reachable",
        503,
        true,
      );
    }

    let payload;
    try {
      payload = await res.json();
    } catch {
      throw new ApiError(
        "CONNECTOR_BAD_REPLY",
        "Connector service gave an unexpected reply",
        502,
        false,
      );
    }

    if (payload?.ok === true) {
      return payload.data ?? {};
    }

    const error = payload?.error || {};
    const message = redact(
      secret,
      error.message || "Connector service request failed",
    );
    throw new ApiError(
      String(error.code || "CONNECTOR_ERROR"),
      message,
      res.ok ? 502 : res.status,
      Boolean(error.retryable),
    );
  }

  return { callService };
}
