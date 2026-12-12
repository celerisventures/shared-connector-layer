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

