import assert from "node:assert/strict";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { createConnectorClient } from "../connector/client.js";
import { resetCatalogCache } from "../connector/catalog.js";
import { indexCatalog } from "../connector/catalog.js";
import { ENABLED_ACTIONS, getAllowedAction } from "../connector/policy.js";
import { CATALOG_FIXTURE } from "./catalogFixture.js";
import { ConnectionOwner } from "../models/ConnectionOwner.js";
import { Session } from "../models/Session.js";
import { User } from "../models/User.js";
import { startStubService } from "./stubService.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";
const SECRET = "actions-test-secret";

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

describe("actions", () => {
  let stub;
  let store;
  let lastActionBody;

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
    lastActionBody = null;
    store = {
      connections: [
        {
          id: "conn_slack",
          connector: "slack",
          status: "connected",
          account_label: "A",
          created_at: "2026-01-01T00:00:00.000Z",
          reference: null,
        },
        {
          id: "conn_gmail",
          connector: "gmail",
          status: "connected",
          account_label: "G",
          created_at: "2026-01-01T00:00:00.000Z",
          reference: null,
        },
      ],
    };
  });

  after(async () => {
    if (stub) await stub.close();
    await mongoose.disconnect();
  });

  async function boot(userIdForRefs) {
    if (userIdForRefs) {
      store.connections = store.connections.map((c) => ({
        ...c,
        reference: userIdForRefs,
      }));
    }
    stub = await startStubService({
      handlers: {
        "GET /v1/connections": () => ({
          payload: { ok: true, data: { connections: store.connections } },
        }),
        "*": (entry) => {
          if (
            entry.method === "POST" &&
            entry.path.startsWith("/v1/connections/") &&
            entry.path.includes("/actions/")
          ) {
            lastActionBody = entry.json;
            const action = entry.path.split("/actions/")[1];
            return {
              payload: {
                ok: true,
                data:
                  action === "email.get"
                    ? {
                        id: "em_1",
                        text: "hi",
                        html: "<b>hi</b>",
                        nested: { html: "<i>x</i>", ok: true },
                      }
                    : { ok: true, echo: entry.json },
              },
            };
          }
          return {
            status: 404,
            payload: {
              ok: false,
              error: { code: "NOT_FOUND", message: "no", retryable: false },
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
    const reg = await platform(agent.post("/api/auth/register")).send({
      email: `act-${Date.now()}@example.com`,
      password: "password1234",
    });
    const userId = reg.body.data.user.id;
    store.connections = store.connections.map((c) => ({
      ...c,
      reference: userId,
    }));
    return { app, agent, userId };
  }

  it("every action Bridge offers is one the service describes", () => {
    // The names here; the shapes from the service. An enabled name the service
    // does not describe would be dead, and is caught before anyone clicks it.
    const catalog = indexCatalog(CATALOG_FIXTURE);
    for (const [connector, names] of Object.entries(ENABLED_ACTIONS)) {
      for (const name of names) {
        const described = getAllowedAction(catalog, connector, name);
        assert.ok(described, `${connector}.${name} is enabled but not in the catalog`);
        assert.equal(typeof described.writes, "boolean", `${connector}.${name} writes`);
        assert.ok(Array.isArray(described.fields), `${connector}.${name} fields`);
      }
    }
  });

  it("an action Bridge does not offer is refused even though the service has it", () => {
    const catalog = indexCatalog(CATALOG_FIXTURE);
    assert.ok(catalog.action("gmail", "email.send"), "fixture has it");
    assert.equal(getAllowedAction(catalog, "gmail", "no.such.action"), null);
  });

  it("an action whose inputs the service does not describe is not offered", () => {
    // Without a field list there is nothing to filter an payload against,
    // so the action is withheld rather than passed through unchecked.
    const stripped = structuredClone(CATALOG_FIXTURE);
    const gmail = stripped.connectors.find((c) => c.id === "gmail");
    delete gmail.actions.find((a) => a.name === "email.send").input;
    const catalog = indexCatalog(stripped);
    assert.equal(getAllowedAction(catalog, "gmail", "email.send"), null);
  });

  it("action not in the table → ACTION_NOT_ALLOWED and no request to stub", async () => {
    const { agent } = await boot();
    const before = stub.requests.filter((r) =>
      r.path.includes("/actions/"),
    ).length;
    const res = await platform(
      agent.post("/api/connections/conn_slack/actions/channel.watch"),
    ).send({ payload: {} });
    assert.equal(res.status, 403);
    assert.equal(res.body.error.code, "ACTION_NOT_ALLOWED");
    const after = stub.requests.filter((r) =>
      r.path.includes("/actions/"),
    ).length;
    assert.equal(after, before);
  });

  it("action allowed for another connector is refused", async () => {
    const { agent } = await boot();
    const res = await platform(
      agent.post("/api/connections/conn_gmail/actions/message.send"),
    )
      .set("Idempotency-Key", "idem-key-1")
      .send({ payload: { target: "C1", text: "hi" } });
    assert.equal(res.status, 403);
    assert.equal(res.body.error.code, "ACTION_NOT_ALLOWED");
  });

  it("fields not listed are dropped; write key forwarded; html stripped", async () => {
    const { agent } = await boot();
    const res = await platform(
      agent.post("/api/connections/conn_slack/actions/message.send"),
    )
      .set("Idempotency-Key", "idem-key-99")
      .send({
        payload: { target: "C1", text: "hi", extra: "drop-me", html: "<b>" },
      });
    assert.equal(res.status, 200);
    assert.deepEqual(lastActionBody, { target: "C1", text: "hi" });
    const actionReq = stub.requests.find((r) =>
      r.path.includes("/actions/message.send"),
    );
    assert.equal(actionReq.headers["idempotency-key"], "idem-key-99");

    const mail = await platform(
      agent.post("/api/connections/conn_gmail/actions/email.get"),
    ).send({ payload: { messageId: "em_1" } });
    assert.equal(mail.status, 200);
    assert.equal(mail.body.data.result.html, undefined);
    assert.equal(mail.body.data.result.nested.html, undefined);
    assert.equal(mail.body.data.result.nested.ok, true);
  });

  it("write without valid Idempotency-Key → INVALID_INPUT", async () => {
    const { agent } = await boot();
    const res = await platform(
      agent.post("/api/connections/conn_slack/actions/message.send"),
    ).send({ payload: { target: "C1", text: "hi" } });
    assert.equal(res.status, 400);
    assert.equal(res.body.error.code, "INVALID_INPUT");
  });

  it("another user's connection id → NOT_FOUND", async () => {
    const { app } = await boot();
    const other = request.agent(app);
    await platform(other.post("/api/auth/register")).send({
      email: "other-act@example.com",
      password: "password1234",
    });
    const res = await platform(
      other.post("/api/connections/conn_slack/actions/channel.list"),
    ).send({ payload: {} });
    assert.equal(res.status, 404);
    assert.equal(res.body.error.code, "NOT_FOUND");
  });

  it("body over 100KB refused; drive.upload allows ~7MB and refuses larger", async () => {
    const { agent, userId } = await boot();
    store.connections.push({
      id: "conn_drive",
      connector: "gdrive",
      status: "connected",
      account_label: "D",
      created_at: "2026-01-01T00:00:00.000Z",
      reference: userId,
    });

    const big = "x".repeat(100 * 1024 + 50);
    const tooBig = await platform(
      agent.post("/api/connections/conn_slack/actions/channel.list"),
    ).send({ payload: { pageToken: big } });
    assert.equal(tooBig.status, 400);
    assert.equal(tooBig.body.error.code, "INVALID_INPUT");

    const okUpload = await platform(
      agent.post("/api/connections/conn_drive/actions/drive.upload"),
    )
      .set("Idempotency-Key", "upload-key-1")
      .send({
        payload: {
          name: "a.bin",
          mimeType: "application/octet-stream",
          contentBase64: Buffer.alloc(1024).toString("base64"),
        },
      });
    assert.equal(okUpload.status, 200);

    const huge = Buffer.alloc(6 * 1024 * 1024).toString("base64");
    const logs = [];
    const origLog = console.log;
    const origErr = console.error;
    console.log = (...a) => logs.push(a.join(" "));
    console.error = (...a) => logs.push(a.join(" "));
    try {
      const refuse = await platform(
        agent.post("/api/connections/conn_drive/actions/drive.upload"),
      )
        .set("Idempotency-Key", "upload-key-2")
        .send({
          payload: {
            name: "big.bin",
            mimeType: "application/octet-stream",
            contentBase64: huge,
          },
        });
      assert.equal(refuse.status, 400);
      assert.equal(refuse.body.error.code, "INVALID_INPUT");
      assert.equal(
        logs.some((line) => line.includes(huge.slice(0, 40))),
        false,
      );
    } finally {
      console.log = origLog;
      console.error = origErr;
    }
  });
});
