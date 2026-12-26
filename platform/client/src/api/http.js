import { ApiError } from "./errors.js";

// "/login" at the root in dev, "/app/login" under the deployed base path.
const LOGIN_PATH = `${(import.meta.env.BASE_URL || "/").replace(/\/$/, "")}/login`;

async function request(
  path,
  { method = "GET", body, idempotencyKey, fetchImpl = fetch } = {},
) {
  const headers = {
    "X-Requested-With": "platform",
    Accept: "application/json",
  };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;

  const res = await fetchImpl(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  // Session expired on an API call → send to login.
  // Do not hard-redirect for auth probes or when already on /login (avoids reload loops).
  if (res.status === 401 && typeof window !== "undefined") {
    const onLogin = window.location.pathname === LOGIN_PATH;
    const authProbe =
      path === "/api/auth/me" ||
      path === "/api/auth/login" ||
      path === "/api/auth/register";
    if (!onLogin && !authProbe) {
      window.location.assign(LOGIN_PATH);
    }
  }

  let payload;
  try {
    payload = await res.json();
  } catch {
    throw new ApiError("CONNECTOR_BAD_REPLY", "Bad reply from server", {
      retryable: false,
      status: res.status || 502,
    });
  }

  if (payload?.ok === true) {
    return payload.data ?? {};
  }

  const error = payload?.error || {};
  throw new ApiError(
    String(error.code || "INTERNAL_ERROR"),
    String(error.message || "Request failed"),
    {
      retryable: Boolean(error.retryable),
      status: res.status || 500,
    },
  );
}

export function createHttpApi(fetchImpl = fetch) {
  return {
    register(email, password, role) {
      return request("/api/auth/register", {
        method: "POST",
        body: { email, password, ...(role ? { role } : {}) },
        fetchImpl,
      });
    },
    login(email, password) {
      return request("/api/auth/login", {
        method: "POST",
        body: { email, password },
        fetchImpl,
      });
    },
    logout() {
      return request("/api/auth/logout", { method: "POST", body: {}, fetchImpl });
    },
    me() {
      return request("/api/auth/me", { fetchImpl });
    },
    tools() {
      return request("/api/tools", { fetchImpl });
    },
    connections() {
      return request("/api/connections", { fetchImpl });
    },
    connect(connector, extra) {
      return request("/api/connections/session", {
        method: "POST",
        body: { connector, ...extra },
        fetchImpl,
      });
    },
    disconnect(id) {
      return request(`/api/connections/${encodeURIComponent(id)}`, {
        method: "DELETE",
        fetchImpl,
      });
    },
    runAction(id, action, payload, idempotencyKey) {
      return request(
        `/api/connections/${encodeURIComponent(id)}/actions/${encodeURIComponent(action)}`,
        {
          method: "POST",
          body: { payload: payload || {} },
          idempotencyKey,
          fetchImpl,
        },
      );
    },
    events({ before, limit } = {}) {
      const qs = new URLSearchParams();
      if (before) qs.set("before", before);
      if (limit) qs.set("limit", String(limit));
      const q = qs.toString();
      return request(`/api/events${q ? `?${q}` : ""}`, { fetchImpl });
    },
    adminUsage() {
      return request("/api/admin/usage", { fetchImpl });
    },
    adminProducts() {
      return request("/api/admin/products", { fetchImpl });
    },
    adminIntegrations() {
      return request("/api/admin/integrations", { fetchImpl });
    },
    adminVariables() {
      return request("/api/admin/variables", { fetchImpl });
    },
    listApiKeys() {
      return request("/api/api-keys", { fetchImpl });
    },
    createApiKey(name, productId) {
      return request("/api/api-keys", {
        method: "POST",
        body: { name, productId },
        fetchImpl,
      });
    },
    deleteApiKey(id) {
      return request(`/api/api-keys/${encodeURIComponent(id)}`, {
        method: "DELETE",
        fetchImpl,
      });
    },
    nodeTypes() {
      return request("/api/node-types", { fetchImpl });
    },
    flowTemplates() {
      return request("/api/flow-templates", { fetchImpl });
    },
    listFlows() {
      return request("/api/flows", { fetchImpl });
    },
    getFlow(id) {
      return request(`/api/flows/${encodeURIComponent(id)}`, { fetchImpl });
    },
    createFlow(body) {
      return request("/api/flows", { method: "POST", body, fetchImpl });
    },
    updateFlow(id, body) {
      return request(`/api/flows/${encodeURIComponent(id)}`, {
        method: "PUT",
        body,
        fetchImpl,
      });
    },
    deleteFlow(id) {
      return request(`/api/flows/${encodeURIComponent(id)}`, {
        method: "DELETE",
        fetchImpl,
      });
    },
    runFlow(id, { triggerData, confirmRealSend } = {}) {
      return request(`/api/flows/${encodeURIComponent(id)}/runs`, {
        method: "POST",
        body: {
          triggerData,
          ...(confirmRealSend ? { confirmRealSend: true } : {}),
        },
        fetchImpl,
      });
    },
    getRun(id) {
      return request(`/api/runs/${encodeURIComponent(id)}`, { fetchImpl });
    },
    blocks() {
      return request("/api/blocks", { fetchImpl });
    },
    createBlock(body) {
      return request("/api/admin/blocks", { method: "POST", body, fetchImpl });
    },
    updateBlock(key, body) {
      return request(`/api/admin/blocks/${encodeURIComponent(key)}`, {
        method: "PUT",
        body,
        fetchImpl,
      });
    },
    resetBlock(key) {
      return request(`/api/admin/blocks/${encodeURIComponent(key)}/reset`, {
        method: "POST",
        body: {},
        fetchImpl,
      });
    },
    updateProvider(id, body) {
      return request(`/api/admin/providers/${encodeURIComponent(id)}`, {
        method: "PUT",
        body,
        fetchImpl,
      });
    },
    resetProvider(id) {
      return request(`/api/admin/providers/${encodeURIComponent(id)}/reset`, {
        method: "POST",
        body: {},
        fetchImpl,
      });
    },
    deleteBlock(key) {
      return request(`/api/admin/blocks/${encodeURIComponent(key)}`, {
        method: "DELETE",
        fetchImpl,
      });
    },
  };
}

export const httpApi = createHttpApi();
