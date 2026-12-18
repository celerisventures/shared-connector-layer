import { describe, expect, it, vi } from "vitest";
import { ApiError } from "./errors.js";
import { createHttpApi } from "./http.js";

describe("httpApi", () => {
  it("sends credentials same-origin and X-Requested-With platform", async () => {
    const fetchImpl = vi.fn(async () => ({
      status: 200,
      json: async () => ({ ok: true, data: { user: { id: "1", email: "a@example.com", role: "client_admin" } } }),
    }));
    const api = createHttpApi(fetchImpl);
    await api.me();
    expect(fetchImpl).toHaveBeenCalledWith(
      "/api/auth/me",
      expect.objectContaining({
        credentials: "same-origin",
        headers: expect.objectContaining({
          "X-Requested-With": "platform",
        }),
      }),
    );
  });

  it("maps error envelope to ApiError", async () => {
    const fetchImpl = vi.fn(async () => ({
      status: 403,
      json: async () => ({
        ok: false,
        error: {
          code: "ACTION_NOT_ALLOWED",
          message: "nope",
          retryable: false,
        },
      }),
    }));
    const api = createHttpApi(fetchImpl);
    await expect(api.tools()).rejects.toMatchObject({
      code: "ACTION_NOT_ALLOWED",
      message: "nope",
      status: 403,
    });
    await expect(api.tools()).rejects.toBeInstanceOf(ApiError);
  });

  it("runAction sends payload wrapper and Idempotency-Key", async () => {
    const fetchImpl = vi.fn(async () => ({
      status: 200,
      json: async () => ({ ok: true, data: { result: { ok: true } } }),
    }));
    const api = createHttpApi(fetchImpl);
    await api.runAction("c1", "message.send", { text: "hi" }, "idem-12345678");
    expect(fetchImpl).toHaveBeenCalledWith(
      "/api/connections/c1/actions/message.send",
      expect.objectContaining({
        method: "POST",
        credentials: "same-origin",
        body: JSON.stringify({ payload: { text: "hi" } }),
        headers: expect.objectContaining({
          "X-Requested-With": "platform",
          "Idempotency-Key": "idem-12345678",
        }),
      }),
    );
  });

  it("connect posts the extra sign-in inputs", async () => {
    const fetchImpl = vi.fn(async () => ({
      status: 200,
      json: async () => ({ ok: true, data: {} }),
    }));
    await createHttpApi(fetchImpl).connect("jira", {
      siteUrl: "https://a.atlassian.net",
    });
    expect(fetchImpl).toHaveBeenCalledWith(
      "/api/connections/session",
      expect.objectContaining({
        body: JSON.stringify({
          connector: "jira",
          siteUrl: "https://a.atlassian.net",
        }),
      }),
    );
  });

  it("401 on me does not hard-redirect (AuthProvider handles it)", async () => {
    const assign = vi.fn();
    vi.stubGlobal("window", { location: { assign, pathname: "/connected-apps" } });
    const fetchImpl = vi.fn(async () => ({
      status: 401,
      json: async () => ({
        ok: false,
        error: { code: "UNAUTHORIZED", message: "no", retryable: false },
      }),
    }));
    const api = createHttpApi(fetchImpl);
    await expect(api.me()).rejects.toBeInstanceOf(ApiError);
    expect(assign).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("401 on other routes returns the user to /login", async () => {
    const assign = vi.fn();
    vi.stubGlobal("window", { location: { assign, pathname: "/connected-apps" } });
    const fetchImpl = vi.fn(async () => ({
      status: 401,
      json: async () => ({
        ok: false,
        error: { code: "UNAUTHORIZED", message: "no", retryable: false },
      }),
    }));
    const api = createHttpApi(fetchImpl);
    await expect(api.tools()).rejects.toBeInstanceOf(ApiError);
    expect(assign).toHaveBeenCalledWith("/login");
    vi.unstubAllGlobals();
  });
});


describe("httpApi workflows", () => {
  function okFetch(data = {}) {
    return vi.fn(async () => ({
      status: 200,
      json: async () => ({ ok: true, data }),
    }));
  }

  it("listFlows GETs /api/flows", async () => {
    const fetchImpl = okFetch({ flows: [] });
    await createHttpApi(fetchImpl).listFlows();
    expect(fetchImpl).toHaveBeenCalledWith(
      "/api/flows",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("createFlow POSTs the body with the platform header", async () => {
    const fetchImpl = okFetch({ flow: { id: "f1" } });
    await createHttpApi(fetchImpl).createFlow({ templateId: "email-triage-keywords" });
    expect(fetchImpl).toHaveBeenCalledWith(
      "/api/flows",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ templateId: "email-triage-keywords" }),
        headers: expect.objectContaining({ "X-Requested-With": "platform" }),
      }),
    );
  });

  it("updateFlow PUTs and deleteFlow DELETEs by id", async () => {
    const fetchImpl = okFetch({});
    const api = createHttpApi(fetchImpl);
    await api.updateFlow("f 1", { name: "x", nodes: [], edges: [] });
    await api.deleteFlow("f 1");
    expect(fetchImpl).toHaveBeenNthCalledWith(
      1,
      "/api/flows/f%201",
      expect.objectContaining({ method: "PUT" }),
    );
    expect(fetchImpl).toHaveBeenNthCalledWith(
      2,
      "/api/flows/f%201",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("runFlow POSTs the trigger data and the confirmation flag", async () => {
    const fetchImpl = okFetch({ run: {}, steps: [] });
    const triggerData = { from: "a", subject: "b", body: "c", messageId: "d" };
    await createHttpApi(fetchImpl).runFlow("f1", { triggerData, confirmRealSend: true });
    expect(fetchImpl).toHaveBeenCalledWith(
      "/api/flows/f1/runs",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ triggerData, confirmRealSend: true }),
      }),
    );
  });

  it("getRun, nodeTypes and flowTemplates use their routes", async () => {
    const fetchImpl = okFetch({});
    const api = createHttpApi(fetchImpl);
    await api.getRun("r1");
    await api.nodeTypes();
    await api.flowTemplates();
    expect(fetchImpl.mock.calls.map((c) => c[0])).toEqual([
      "/api/runs/r1",
      "/api/node-types",
      "/api/flow-templates",
    ]);
  });
});
