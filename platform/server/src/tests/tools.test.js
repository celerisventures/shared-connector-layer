import assert from "node:assert/strict";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { createConnectorClient } from "../connector/client.js";
import { ALLOWED_ACTIONS, TOOL_META } from "../connector/policy.js";
import { User } from "../models/User.js";
import { Session } from "../models/Session.js";
import { startStubService } from "./stubService.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";
const SECRET = "tools-test-secret";

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

describe("whatsapp catalog allow list", () => {
  it("enables message.send and media.get", () => {
    const send = ALLOWED_ACTIONS.whatsapp["message.send"];
    const media = ALLOWED_ACTIONS.whatsapp["media.get"];
    assert.equal(TOOL_META.whatsapp.name, "WhatsApp");
    assert.equal(TOOL_META.whatsapp.kind, "messaging");
    assert.equal(send.writes, true);
    assert.deepEqual(send.fields, [
      { name: "to", type: "text", required: true },
      { name: "text", type: "longtext", required: true },
    ]);
    assert.equal(media.writes, false);
    assert.deepEqual(media.fields, [
      { name: "mediaId", type: "text", required: true },
    ]);
  });
});

describe("/api/tools", () => {
  let stub;
  let app;

  before(async () => {
    assertTestDatabase(TEST_URI);
    await mongoose.connect(TEST_URI);
  });

  beforeEach(async () => {
    await Promise.all([User.deleteMany({}), Session.deleteMany({})]);
    if (stub) {
      await stub.close();
      stub = null;
    }
  });

  after(async () => {
    if (stub) await stub.close();
    await mongoose.disconnect();
  });

  async function signedInApp(catalogHandlers) {
    stub = await startStubService({ handlers: catalogHandlers });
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
      email: "tools@example.com",
      password: "password1234",
    });
    return agent;
  }

  it("merges catalog with allow list; unknown action enabled:false; unknown connector appears; mode fake", async () => {
    const agent = await signedInApp({
      "GET /v1/connectors": () => ({
        payload: {
          ok: true,
          data: {
            connectors: [
              {
                id: "slack",
                type: "chat",
                auth: "fake",
                passthrough: false,
                actions: [
                  { name: "channel.list", required: [], writes: false },
                  { name: "message.send", required: ["target", "text"], writes: true },
                  { name: "channel.watch", required: ["channelId"], writes: false },
                ],
              },
              {
                id: "brand-new-tool",
                type: "other",
                auth: "oauth",
                actions: [
                  { name: "weird.action", required: ["x"], writes: false },
                ],
              },
            ],
          },
        },
      }),
    });

    const res = await agent.get("/api/tools");
    assert.equal(res.status, 200);
    assert.equal(res.body.ok, true);
    assert.equal(res.body.data.mode, "fake");

    const slack = res.body.data.tools.find((t) => t.id === "slack");
    assert.ok(slack);
    const list = slack.actions.find((a) => a.name === "channel.list");
    const send = slack.actions.find((a) => a.name === "message.send");
    const watch = slack.actions.find((a) => a.name === "channel.watch");
    assert.equal(list.enabled, true);
    assert.equal(send.enabled, true);
    assert.equal(send.writes, true);
    assert.equal(watch.enabled, false);

    const unknown = res.body.data.tools.find((t) => t.id === "brand-new-tool");
    assert.ok(unknown);
    assert.equal(unknown.name, "brand-new-tool");
    assert.equal(unknown.actions[0].enabled, false);
  });

  it("mode is live when no catalog auth is fake", async () => {
    const agent = await signedInApp({
      "GET /v1/connectors": () => ({
        payload: {
          ok: true,
          data: {
            connectors: [
              {
                id: "slack",
                type: "chat",
                auth: "oauth",
                actions: [
                  { name: "channel.list", required: [], writes: false },
                ],
              },
            ],
          },
        },
      }),
    });
    const res = await agent.get("/api/tools");
    assert.equal(res.body.data.mode, "live");
  });
});
