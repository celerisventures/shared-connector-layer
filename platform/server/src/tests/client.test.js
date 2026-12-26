import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";
import { createConnectorClient } from "../connector/client.js";
import { resetCatalogCache } from "../connector/catalog.js";
import { ApiError } from "../respond.js";
import { startStubService } from "./stubService.js";

const SECRET = "test-product-secret-value";

describe("connector client", () => {
  let stub;

  afterEach(async () => {
    if (stub) {
      await stub.close();
      stub = null;
    }
  });

  it("sends the Bearer secret", async () => {
    stub = await startStubService({
      handlers: {
        "GET /v1/connectors": () => ({
          payload: { ok: true, data: { connectors: [] } },
        }),
      },
    });
    const { callService } = createConnectorClient({
      baseUrl: stub.baseUrl,
      secret: SECRET,
    });
    await callService("GET", "/v1/connectors");
    assert.equal(stub.requests.length, 1);
    assert.equal(stub.requests[0].headers.authorization, `Bearer ${SECRET}`);
  });

  it("passes through the service's code, message, status and retryable", async () => {
    stub = await startStubService({
      handlers: {
        "POST /v1/connections/x/actions/message.send": () => ({
          status: 429,
          payload: {
            ok: false,
            error: {
              code: "RATE_LIMITED",
              message: "Slow down",
              retryable: true,
            },
          },
        }),
      },
    });
    const { callService } = createConnectorClient({
      baseUrl: stub.baseUrl,
      secret: SECRET,
    });
    await assert.rejects(
      () =>
        callService("POST", "/v1/connections/x/actions/message.send", {
          body: { text: "hi" },
          write: true,
          idempotencyKey: "abc-def-12",
        }),
      (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.code, "RATE_LIMITED");
        assert.equal(err.message, "Slow down");
        assert.equal(err.status, 429);
        assert.equal(err.retryable, true);
        assert.equal(String(err.message).includes(SECRET), false);
        return true;
      },
    );
  });

  it("no server on the port → CONNECTOR_UNREACHABLE", async () => {
    const { callService } = createConnectorClient({
      baseUrl: "http://127.0.0.1:59999",
      secret: SECRET,
      timeoutMs: 200,
    });
    await assert.rejects(
      () => callService("GET", "/v1/connectors"),
      (err) => {
        assert.equal(err.code, "CONNECTOR_UNREACHABLE");
        assert.equal(err.status, 503);
        assert.equal(JSON.stringify(err).includes(SECRET), false);
        return true;
      },
    );
  });

  it("non-JSON reply → CONNECTOR_BAD_REPLY", async () => {
    stub = await startStubService({
      handlers: {
        "GET /v1/connectors": () => ({
          __raw: true,
          status: 200,
          headers: { "Content-Type": "text/plain" },
          body: "not-json",
        }),
      },
    });
    const { callService } = createConnectorClient({
      baseUrl: stub.baseUrl,
      secret: SECRET,
    });
    await assert.rejects(
      () => callService("GET", "/v1/connectors"),
      (err) => {
        assert.equal(err.code, "CONNECTOR_BAD_REPLY");
        assert.equal(err.status, 502);
        return true;
      },
    );
  });

  it("write timeout → OUTCOME_UNKNOWN, retryable false, exactly one request", async () => {
    stub = await startStubService({ hangWrites: true });
    const { callService } = createConnectorClient({
      baseUrl: stub.baseUrl,
      secret: SECRET,
      timeoutMs: 50,
    });
    await assert.rejects(
      () =>
        callService("POST", "/v1/connections/c1/actions/message.send", {
          body: { target: "C1", text: "hi" },
          write: true,
          idempotencyKey: "idem-12345678",
        }),
      (err) => {
        assert.equal(err.code, "OUTCOME_UNKNOWN");
        assert.equal(err.retryable, false);
        assert.equal(String(err.message).includes(SECRET), false);
        return true;
      },
    );
    assert.equal(stub.requests.length, 1);
  });
});
