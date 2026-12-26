import assert from "node:assert/strict";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { createConnectorClient } from "../connector/client.js";
import { resetCatalogCache } from "../connector/catalog.js";
import { ConnectionOwner } from "../models/ConnectionOwner.js";
import { Session } from "../models/Session.js";
import { User } from "../models/User.js";
import { startStubService } from "./stubService.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";
const SECRET = "connections-test-secret";
const CLIENT_ORIGIN = "http://localhost:5174";

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

describe("connections per user", () => {
  let stub;
  let store;

  before(async () => {
    assertTestDatabase(TEST_URI);
    await mongoose.connect(TEST_URI);
  });

  beforeEach(async () => {
    resetCatalogCache();
    await Promise.all([
      User.deleteMany({}),
      Session.deleteMany({}),
      ConnectionOwner.deleteMany({}),
    ]);
    if (stub) {
      await stub.close();
      stub = null;
    }
    store = {
      connectors: [
        {
          id: "slack",
          type: "chat",
          auth: "oauth",
          actions: [{ name: "channel.list", required: [], writes: false }],
        },
        {
          id: "hubspot",
          type: "crm",
          auth: "fake",
          actions: [{ name: "contact.list", required: [], writes: false }],
        },
        { id: "teams", type: "chat", auth: "oauth", actions: [] },
        { id: "jira", type: "issues", auth: "oauth", actions: [] },
        { id: "whatsapp", type: "messaging", auth: "bridge", actions: [] },
        { id: "anthropic", type: "llm", auth: "key", actions: [] },
      ],
      connections: [],
    };
  });

  after(async () => {
    if (stub) await stub.close();
    await mongoose.disconnect();
  });

  async function boot() {
    stub = await startStubService({
      handlers: {
        "GET /v1/connectors": () => ({
          payload: { ok: true, data: { connectors: store.connectors } },
        }),
        "GET /v1/connections": () => ({
          payload: { ok: true, data: { connections: store.connections } },
        }),
        "POST /v1/connections/session": (entry) => {
          if (entry.json?.connector === "whatsapp") {
            return {
              payload: { ok: true, data: { connectionId: "wa_1", pairingCode: "ABCD-1234" } },
            };
          }
          return {
            payload: {
              ok: true,
              data: {
                connectUrl: `https://example.com/oauth?ref=${entry.json?.reference}`,
                received: entry.json,
              },
            },
          };
        },
        "POST /v1/connections/key": (entry) => {
          if (entry.json?.apiKey === "sk-bad-key-000") {
            return {
              status: 400,
              payload: {
                ok: false,
                error: { code: "INVALID_INPUT", message: "Anthropic refused this API key", retryable: false },
              },
            };
          }
          const conn = {
            id: `key_${store.connections.length + 1}`,
            connector: entry.json.connector,
            status: "connected",
            account_label: "Anthropic key …7890",
            created_at: "2026-01-01T00:00:00.000Z",
            reference: entry.json.reference,
          };
          store.connections.push(conn);
          return { payload: { ok: true, data: conn } };
        },
        "POST /v1/connections/fake": (entry) => {
          const conn = {
            id: `fake_${entry.json.connector}_${store.connections.length + 1}`,
            connector: entry.json.connector,
            status: "connected",
            account_label: "Sample HubSpot (example.com)",
            created_at: "2026-01-01T00:00:00.000Z",
            reference: null,
          };
          store.connections.push(conn);
          return { payload: { ok: true, data: conn } };
        },
        "*": (entry) => {
          if (entry.method === "DELETE" && entry.path.startsWith("/v1/connections/")) {
            const id = entry.path.split("/").pop();
            const conn = store.connections.find((c) => c.id === id);
            if (!conn) {
              return {
                status: 404,
                payload: {
                  ok: false,
                  error: { code: "NOT_FOUND", message: "missing", retryable: false },
                },
              };
            }
            conn.status = "disconnected";
            return {
              payload: {
                ok: true,
                data: { id, status: "disconnected", revoked: false },
              },
            };
          }
          return {
            status: 404,
            payload: {
              ok: false,
              error: { code: "NOT_FOUND", message: "no handler", retryable: false },
            },
          };
        },
      },
    });

    const connectorClient = createConnectorClient({
      baseUrl: stub.baseUrl,
      secret: SECRET,
    });
    const app = createApp(
      {
        port: 5300,
        clientOrigin: CLIENT_ORIGIN,
        mongodbUri: TEST_URI,
        connectorServiceUrl: stub.baseUrl,
        connectorProductSecret: SECRET,
        connectorWebhookSecret: "wh",
        nodeEnv: "test",
      },
      { connectorClient },
    );
    return app;
  }

  async function register(app, email) {
    const agent = request.agent(app);
    const res = await platform(agent.post("/api/auth/register")).send({
      email,
      password: "password1234",
    });
    assert.equal(res.status, 201);
    return { agent, userId: res.body.data.user.id };
  }

  it("list shows only own, hides disconnected and ownerless, five public fields", async () => {
    const app = await boot();
    const { agent, userId } = await register(app, "a@example.com");

    store.connections = [
      {
        id: "own_ref",
        connector: "slack",
        status: "connected",
        account_label: "Mine",
        created_at: "2026-01-02T00:00:00.000Z",
        reference: userId,
      },
      {
        id: "other_ref",
        connector: "slack",
        status: "connected",
        account_label: "Other",
        created_at: "2026-01-02T00:00:00.000Z",
        reference: "someone-else",
      },
      {
        id: "ownerless",
        connector: "slack",
        status: "connected",
        account_label: "None",
        created_at: "2026-01-02T00:00:00.000Z",
        reference: null,
      },
      {
        id: "gone",
        connector: "slack",
        status: "disconnected",
        account_label: "Old",
        created_at: "2026-01-01T00:00:00.000Z",
        reference: userId,
      },
    ];

    const res = await agent.get("/api/connections");
    assert.equal(res.status, 200);
    assert.deepEqual(res.body.data.connections, [
      {
        id: "own_ref",
        connector: "slack",
        status: "connected",
        accountLabel: "Mine",
        createdAt: "2026-01-02T00:00:00.000Z",
      },
    ]);
    const keys = Object.keys(res.body.data.connections[0]).sort();
    assert.deepEqual(keys, [
      "accountLabel",
      "connector",
      "createdAt",
      "id",
      "status",
    ]);
  });

  it("session sends reference=user.id and returnUrl, ignores browser values", async () => {
    const app = await boot();
    const { agent, userId } = await register(app, "sess@example.com");

    const res = await platform(agent.post("/api/connections/session")).send({
      connector: "slack",
      reference: "forged",
      returnUrl: "https://evil.example/phish",
    });
    assert.equal(res.status, 200);
    assert.ok(res.body.data.connectUrl);

    const sessionReq = stub.requests.find(
      (r) => r.method === "POST" && r.path === "/v1/connections/session",
    );
    assert.ok(sessionReq);
    assert.equal(sessionReq.json.reference, userId);
    assert.equal(sessionReq.json.returnUrl, `${CLIENT_ORIGIN}/connected`);
    assert.equal(sessionReq.json.connector, "slack");
  });

  it("unknown connector → NOT_FOUND", async () => {
    const app = await boot();
    const { agent } = await register(app, "u@example.com");
    const res = await platform(agent.post("/api/connections/session")).send({
      connector: "not-a-tool",
    });
    assert.equal(res.status, 404);
    assert.equal(res.body.error.code, "NOT_FOUND");
  });

  it("fake mode creates ownership; user B cannot see it", async () => {
    const app = await boot();
    const a = await register(app, "owner@example.com");
    const b = await register(app, "other@example.com");

    const created = await platform(a.agent.post("/api/connections/session")).send({
      connector: "hubspot",
    });
    assert.equal(created.status, 200);
    assert.equal(created.body.data.connection.connector, "hubspot");
    assert.equal(created.body.data.connection.status, "connected");

    const listA = await a.agent.get("/api/connections");
    assert.equal(listA.body.data.connections.length, 1);

    const listB = await b.agent.get("/api/connections");
    assert.equal(listB.body.data.connections.length, 0);
  });

  it("user B deleting A's id → NOT_FOUND with no DELETE to stub", async () => {
    const app = await boot();
    const a = await register(app, "alice@example.com");
    const b = await register(app, "bob@example.com");

    store.connections = [
      {
        id: "conn_alice",
        connector: "slack",
        status: "connected",
        account_label: "Alice",
        created_at: "2026-01-02T00:00:00.000Z",
        reference: a.userId,
      },
    ];

    const before = stub.requests.filter((r) => r.method === "DELETE").length;
    const res = await platform(b.agent.delete("/api/connections/conn_alice"));
    assert.equal(res.status, 404);
    assert.equal(res.body.error.code, "NOT_FOUND");
    const after = stub.requests.filter((r) => r.method === "DELETE").length;
    assert.equal(after, before);
  });

  it("invalid connection ids → INVALID_INPUT", async () => {
    const app = await boot();
    const { agent } = await register(app, "id@example.com");
    const res = await platform(
      agent.delete(`/api/connections/${encodeURIComponent("bad id!")}`),
    );
    assert.equal(res.status, 400);
    assert.equal(res.body.error.code, "INVALID_INPUT");
  });

  it("disconnect passes revoked through", async () => {
    const app = await boot();
    const { agent, userId } = await register(app, "disc@example.com");
    store.connections = [
      {
        id: "conn_disc",
        connector: "slack",
        status: "connected",
        account_label: "Workspace",
        created_at: "2026-01-02T00:00:00.000Z",
        reference: userId,
      },
    ];

    const res = await platform(agent.delete("/api/connections/conn_disc"));
    assert.equal(res.status, 200);
    assert.equal(res.body.data.revoked, false);
  });

  async function startSession(body) {
    const app = await boot();
    const { agent, userId } = await register(app, "start@example.com");
    const res = await platform(agent.post("/api/connections/session")).send(body);
    const sent = stub.requests.find(
      (r) => r.method === "POST" && r.path === "/v1/connections/session",
    );
    return { res, sent, userId, agent };
  }

  it("teams and jira can start a connection", async () => {
    const app = await boot();
    const { agent } = await register(app, "tj@example.com");
    for (const connector of ["teams", "jira"]) {
      const res = await platform(agent.post("/api/connections/session")).send({ connector });
      assert.equal(res.status, 200, connector);
      assert.ok(res.body.data.connectUrl, connector);
    }
  });

  it("jira forwards siteUrl", async () => {
    const { sent } = await startSession({
      connector: "jira",
      siteUrl: "https://acme.atlassian.net",
    });
    assert.equal(sent.json.siteUrl, "https://acme.atlassian.net");
  });

  it("other connectors drop siteUrl and phone", async () => {
    const { sent } = await startSession({
      connector: "slack",
      siteUrl: "https://acme.atlassian.net",
      phone: "919800000000",
    });
    assert.equal("siteUrl" in sent.json, false);
    assert.equal("phone" in sent.json, false);
  });

  it("whatsapp forwards phone and returns the pairing code", async () => {
    const { res, sent, userId } = await startSession({
      connector: "whatsapp",
      phone: "919800000000",
    });
    assert.equal(sent.json.phone, "919800000000");
    assert.equal(sent.json.reference, userId);
    assert.deepEqual(res.body.data, { connectionId: "wa_1", pairingCode: "ABCD-1234" });
  });

  it("whatsapp without a phone is refused before the service is asked", async () => {
    const { res, sent } = await startSession({ connector: "whatsapp", phone: "  " });
    assert.equal(res.status, 400);
    assert.equal(res.body.error.code, "INVALID_INPUT");
    assert.equal(sent, undefined);
  });

  it("a model provider connects with the user's API key, owned by that user", async () => {
    const app = await boot();
    const { agent, userId } = await register(app, "key@example.com");
    const missing = await platform(agent.post("/api/connections/session")).send({ connector: "anthropic" });
    assert.equal(missing.status, 400);

    const res = await platform(agent.post("/api/connections/session")).send({
      connector: "anthropic",
      apiKey: "sk-test-1234567890",
      reference: "someone-else",
    });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    assert.equal(res.body.data.connection.accountLabel, "Anthropic key …7890");
    assert.ok(!JSON.stringify(res.body).includes("sk-test-1234567890"));
    const sent = stub.requests.find((r) => r.path === "/v1/connections/key");
    assert.deepEqual(sent.json, { connector: "anthropic", apiKey: "sk-test-1234567890", reference: userId });

    const listed = await agent.get("/api/connections");
    assert.deepEqual(listed.body.data.connections.map((c) => c.connector), ["anthropic"]);

    const other = await register(app, "other@example.com");
    const theirs = await other.agent.get("/api/connections");
    assert.deepEqual(theirs.body.data.connections, []);
  });

  it("a refused API key comes back as the service's message", async () => {
    const app = await boot();
    const { agent } = await register(app, "bad@example.com");
    const res = await platform(agent.post("/api/connections/session")).send({
      connector: "anthropic",
      apiKey: "sk-bad-key-000",
    });
    assert.equal(res.status, 400);
    assert.equal(res.body.error.message, "Anthropic refused this API key");
  });

  it("tools include how each connector signs in", async () => {
    const app = await boot();
    const { agent } = await register(app, "tools@example.com");
    const res = await agent.get("/api/tools");
    assert.equal(res.body.data.tools.find((t) => t.id === "whatsapp").auth, "bridge");
  });
});
