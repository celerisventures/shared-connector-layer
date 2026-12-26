import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { createConnectorClient } from "../connector/client.js";
import { resetCatalogCache } from "../connector/catalog.js";
import { ApiKey } from "../models/ApiKey.js";
import { Session } from "../models/Session.js";
import { User } from "../models/User.js";
import { startStubService } from "./stubService.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";
const SECRET = "admin-bridge-test-secret";

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

describe("admin + api-keys", () => {
  let stub;
  let app;

  before(async () => {
    assertTestDatabase(TEST_URI);
    await mongoose.connect(TEST_URI);
  });

  beforeEach(async () => {
    resetCatalogCache();
    await Promise.all([
      User.deleteMany({}),
      Session.deleteMany({}),
      ApiKey.deleteMany({}),
    ]);
    if (stub) {
      await stub.close();
      stub = null;
    }
  });

  after(async () => {
    if (stub) await stub.close();
    await mongoose.disconnect();
  });

  async function signedIn() {
    stub = await startStubService({
      handlers: {
        "GET /v1/admin/usage": () => ({
          payload: {
            ok: true,
            data: {
              connectors: [
                {
                  id: "slack",
                  name: "Slack",
                  products: [{ id: "memry", connectedCount: 2 }],
                },
              ],
            },
          },
        }),
        "GET /v1/admin/products": () => ({
          payload: {
            ok: true,
            data: { products: [{ id: "memry" }, { id: "platform" }] },
          },
        }),
        "GET /v1/admin/integrations": () => ({
          payload: {
            ok: true,
            data: {
              integrations: [
                { id: "slack", configured: true },
                { id: "google", configured: false },
              ],
            },
          },
        }),
        "GET /v1/admin/variables": () => ({
          payload: {
            ok: true,
            data: {
              APP_ENV: "test",
              PUBLIC_BASE_URL: "https://example.test",
              USE_FAKE_ADAPTERS: false,
              ALLOWED_RETURN_URLS: [],
              WEBHOOK_URL_SET: { platform: true },
            },
          },
        }),
      },
    });
    const connectorClient = createConnectorClient({
      baseUrl: stub.baseUrl,
      secret: SECRET,
    });
    app = createApp(
      {
        port: 5300,
        clientOrigin: "http://localhost:5174",
        mongodbUri: TEST_URI,
        connectorServiceUrl: stub.baseUrl,
        connectorProductSecret: SECRET,
        connectorWebhookSecret: "wh",
        nodeEnv: "test",
      },
      { connectorClient },
    );
    const agent = request.agent(app);
    await platform(agent.post("/api/auth/register")).send({
      email: "admin@example.com",
      password: "password1234",
      role: "super_admin",
    });
    return agent;
  }

  it("proxies usage to the connector admin API", async () => {
    const agent = await signedIn();
    const res = await agent.get("/api/admin/usage");
    assert.equal(res.status, 200);
    assert.equal(res.body.data.connectors[0].id, "slack");
    assert.equal(res.body.data.connectors[0].products[0].id, "memry");
    assert.ok(
      stub.requests.some(
        (r) => r.method === "GET" && r.path === "/v1/admin/usage",
      ),
    );
  });

  it("creates an API key and returns secret+hash once", async () => {
    const agent = await signedIn();
    const created = await platform(agent.post("/api/api-keys")).send({
      name: "Memry prod",
      productId: "memry",
    });
    assert.equal(created.status, 201);
    assert.ok(created.body.data.secret);
    assert.equal(
      created.body.data.hash,
      createHash("sha256").update(created.body.data.secret).digest("hex"),
    );
    assert.equal(
      created.body.data.productsEntry,
      `memry:${created.body.data.hash}`,
    );
    assert.equal(created.body.data.key.productId, "memry");
    assert.ok(!("secretHash" in created.body.data.key));

    const listed = await agent.get("/api/api-keys");
    assert.equal(listed.status, 200);
    assert.equal(listed.body.data.keys.length, 1);
    assert.equal(listed.body.data.keys[0].secret, undefined);
    assert.equal(listed.body.data.keys[0].keyPrefix.length, 8);

    const id = listed.body.data.keys[0].id;
    const deleted = await platform(agent.delete(`/api/api-keys/${id}`));
    assert.equal(deleted.status, 200);
    assert.equal(deleted.body.data.deleted, true);

    const after = await agent.get("/api/api-keys");
    assert.equal(after.body.data.keys.length, 0);
  });
});
