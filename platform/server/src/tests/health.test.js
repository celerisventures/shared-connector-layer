import assert from "node:assert/strict";
import { describe, it } from "node:test";
import request from "supertest";
import { createApp } from "../app.js";
import { loadConfig } from "../config.js";

// No mongoose.connect here on purpose: this file runs as its own process, so
// the connection is down and /healthz has to say so. That is what the
// container healthcheck and the deploy gate rely on.
const config = {
  port: 5300,
  bindHost: "127.0.0.1",
  clientOrigin: "http://localhost:5174",
  clientBaseUrl: "http://localhost:5174",
  mongodbUri: "mongodb://127.0.0.1:27017/connector_platform_test",
  connectorServiceUrl: "http://127.0.0.1:5100",
  connectorProductSecret: "test-secret",
  connectorWebhookSecret: "test-webhook",
  nodeEnv: "test",
};

describe("healthz", () => {
  it("is 503 while Mongo is not connected", async () => {
    const res = await request(createApp(config)).get("/healthz");
    assert.equal(res.status, 503);
    assert.deepEqual(res.body, { ok: false, db: "down" });
  });

  it("needs no X-Requested-With header or session", async () => {
    const res = await request(createApp(config)).get("/healthz");
    assert.notEqual(res.status, 401);
    assert.notEqual(res.status, 403);
  });
});

describe("clientBaseUrl", () => {
  it("keeps a path prefix and drops the trailing slash", () => {
    const c = loadConfig({
      CLIENT_ORIGIN: "https://connector.celerisone.com",
      CLIENT_BASE_URL: "https://connector.celerisone.com/app/",
    });
    // The OAuth return URL built from this has to match the connector
    // service's ALLOWED_RETURN_URLS exactly.
    assert.equal(c.clientBaseUrl, "https://connector.celerisone.com/app");
    assert.equal(c.clientOrigin, "https://connector.celerisone.com");
  });

  it("falls back to the origin when CLIENT_BASE_URL is unset", () => {
    const c = loadConfig({ CLIENT_ORIGIN: "http://localhost:5174" });
    assert.equal(c.clientBaseUrl, "http://localhost:5174");
  });
});
