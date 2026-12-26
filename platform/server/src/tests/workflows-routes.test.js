import assert from "node:assert/strict";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { createConnectorClient } from "../connector/client.js";
import { resetCatalogCache } from "../connector/catalog.js";
import { ConnectionOwner } from "../models/ConnectionOwner.js";
import { Flow } from "../models/Flow.js";
import { Run } from "../models/Run.js";
import { RunStep } from "../models/RunStep.js";
import { Session } from "../models/Session.js";
import { User } from "../models/User.js";
import { TEMPLATES } from "../workflows/templates.js";
import { validateFlow } from "../workflows/validate.js";
import { startStubService } from "./stubService.js";
import { CATALOG_FIXTURE } from "./catalogFixture.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";
const SECRET = "workflows-test-secret";
const TEMPLATE = TEMPLATES[0];
const EMAIL = {
  id: "FAKE-M3",
  sender: "meera@example.com",
  subject: "How much is the pro plan? price",
  text: "Hello",
};

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function withConnection(flow, connectionId) {
  const out = clone(flow);
  for (const node of out.nodes) {
    if (node.type === "action") node.config.connectionId = connectionId;
  }
  return out;
}

describe("workflows API", () => {
  let stub;
  let store;
  let connectorAuth;
  let connectionsDown;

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
      Flow.deleteMany({}),
      Run.deleteMany({}),
      RunStep.deleteMany({}),
    ]);
    if (stub) {
      await stub.close();
      stub = null;
    }
    connectorAuth = "fake";
    connectionsDown = false;
    store = { connections: [] };
  });

  after(async () => {
    if (stub) await stub.close();
    await mongoose.disconnect();
  });

  async function boot() {
    stub = await startStubService({
      handlers: {
        "GET /v1/connections": () =>
          connectionsDown
            ? {
                status: 503,
                payload: {
                  ok: false,
                  error: { code: "CONNECTOR_ERROR", message: "down", retryable: true },
                },
              }
            : { payload: { ok: true, data: { connections: store.connections } } },
        // Gmail as the service really describes it, with this test's auth mode.
        "GET /v1/connectors": () => ({
          payload: {
            ok: true,
            data: {
              connectors: CATALOG_FIXTURE.connectors
                .filter((c) => c.id === "gmail")
                .map((c) => ({ ...c, auth: connectorAuth })),
              types: CATALOG_FIXTURE.types,
            },
          },
        }),
        "*": (entry) => {
          if (entry.method === "POST" && entry.path.includes("/actions/email.reply")) {
            return {
              payload: { ok: true, data: { id: "FAKE-R1", html: "<b>x</b>" } },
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
      { connectorClient: createConnectorClient({ baseUrl: stub.baseUrl, secret: SECRET }) },
    );
    async function signUp(email) {
      const agent = request.agent(app);
      const reg = await platform(agent.post("/api/auth/register")).send({
        email,
        password: "password1234",
      });
      return { agent, userId: reg.body.data.user.id };
    }
    const alice = await signUp(`alice-${Date.now()}@example.com`);
    const bob = await signUp(`bob-${Date.now()}@example.com`);
    store.connections = [
      {
        id: "conn_gmail",
        connector: "gmail",
        status: "connected",
        account_label: "G",
        created_at: "2026-01-01T00:00:00.000Z",
        reference: alice.userId,
      },
      {
        id: "conn_bob",
        connector: "gmail",
        status: "connected",
        account_label: "B",
        created_at: "2026-01-01T00:00:00.000Z",
        reference: bob.userId,
      },
    ];
    return { app, alice, bob };
  }

  async function createFlow(agent, flow = withConnection(TEMPLATE.flow, "conn_gmail")) {
    const res = await platform(agent.post("/api/flows")).send({
      name: "Triage",
      nodes: flow.nodes,
      edges: flow.edges,
    });
    assert.equal(res.status, 201, JSON.stringify(res.body));
    return res.body.data.flow;
  }

  function actionRequests() {
    return stub.requests.filter((r) => r.path.includes("/actions/"));
  }

  it("401 without a session", async () => {
    const { app } = await boot();
    const res = await request(app).get("/api/flows");
    assert.equal(res.status, 401);
  });

  it("creates from the template and lists only my flows", async () => {
    const { alice, bob } = await boot();
    const made = await platform(alice.agent.post("/api/flows")).send({
      templateId: TEMPLATE.id,
    });
    assert.equal(made.status, 201);
    assert.equal(made.body.data.flow.name, TEMPLATE.name);
    const mine = await alice.agent.get("/api/flows");
    assert.equal(mine.body.data.flows.length, 1);
    const theirs = await bob.agent.get("/api/flows");
    assert.deepEqual(theirs.body.data.flows, []);
  });

  it("rejects an invalid flow with 400 and keeps the old one on PUT", async () => {
    const { alice } = await boot();
    const flow = await createFlow(alice.agent);
    const bad = clone(flow);
    bad.nodes.push({ id: "trigger-2", type: "trigger", config: { source: "email" } });
    const put = await platform(alice.agent.put(`/api/flows/${flow.id}`)).send({
      name: "x",
      nodes: bad.nodes,
      edges: bad.edges,
    });
    assert.equal(put.status, 400);
    assert.equal(put.body.error.code, "INVALID_INPUT");
    assert.match(put.body.error.message, /exactly one trigger/);
    const got = await alice.agent.get(`/api/flows/${flow.id}`);
    assert.equal(got.body.data.flow.nodes.length, flow.nodes.length);
    assert.equal(got.body.data.flow.name, "Triage");
  });

  it("another user gets 404 for GET, PUT, DELETE and run", async () => {
    const { alice, bob } = await boot();
    const flow = await createFlow(alice.agent);
    const id = flow.id;
    assert.equal((await bob.agent.get(`/api/flows/${id}`)).status, 404);
    assert.equal(
      (
        await platform(bob.agent.put(`/api/flows/${id}`)).send({
          name: "x",
          nodes: flow.nodes,
          edges: flow.edges,
        })
      ).status,
      404,
    );
    assert.equal((await platform(bob.agent.delete(`/api/flows/${id}`))).status, 404);
    assert.equal(
      (await platform(bob.agent.post(`/api/flows/${id}/runs`)).send({ triggerData: EMAIL }))
        .status,
      404,
    );
    assert.equal((await alice.agent.get(`/api/flows/${id}`)).status, 200);
  });

  it("an unknown or malformed id is 404", async () => {
    const { alice } = await boot();
    assert.equal((await alice.agent.get("/api/flows/not-an-id")).status, 404);
    assert.equal((await alice.agent.get("/api/runs/not-an-id")).status, 404);
  });

  it("the template is valid as a draft and lacks only connections for a run", () => {
    assert.deepEqual(validateFlow(TEMPLATE.flow), []);
    const run = validateFlow(TEMPLATE.flow, { forRun: true });
    assert.ok(run.length > 0);
    for (const problem of run) assert.match(problem, /choose a connection/);
  });

  it("a run is refused while no connection is chosen", async () => {
    const { alice } = await boot();
    const made = await platform(alice.agent.post("/api/flows")).send({
      templateId: TEMPLATE.id,
    });
    const res = await platform(
      alice.agent.post(`/api/flows/${made.body.data.flow.id}/runs`),
    ).send({ triggerData: EMAIL });
    assert.equal(res.status, 400);
    assert.equal(res.body.error.code, "INVALID_INPUT");
    assert.match(res.body.error.message, /choose a connection/);
  });

  it("the trigger data must be complete", async () => {
    const { alice } = await boot();
    const flow = await createFlow(alice.agent);
    const res = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: { ...EMAIL, subject: "" },
    });
    assert.equal(res.status, 400);
    assert.equal(res.body.error.code, "INVALID_INPUT");
  });

  it("fake-mode run: a price email gets a reply", async () => {
    const { alice } = await boot();
    const flow = await createFlow(alice.agent);
    const res = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: EMAIL,
    });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    const { run, steps } = res.body.data;
    assert.equal(run.status, "done");
    assert.deepEqual(
      steps.map((s) => s.nodeId),
      ["trigger", "cond-price", "reply-price", "end-price"],
    );

    const calls = actionRequests();
    assert.equal(calls.length, 1);
    assert.equal(calls[0].path, "/v1/connections/conn_gmail/actions/email.reply");
    assert.equal(calls[0].headers["idempotency-key"], `${run.id}-reply-price`);
    const replyNode = TEMPLATE.flow.nodes.find((n) => n.id === "reply-price");
    assert.deepEqual(calls[0].json, {
      messageId: "FAKE-M3",
      text: replyNode.config.fields.text,
    });

    const replyStep = steps.find((s) => s.nodeId === "reply-price");
    assert.equal(replyStep.output.html, undefined);
    assert.equal(replyStep.output.id, "FAKE-R1");

    const again = await alice.agent.get(`/api/runs/${run.id}`);
    assert.equal(again.status, 200);
    assert.deepEqual(
      again.body.data.steps.map((s) => s.nodeId),
      steps.map((s) => s.nodeId),
    );
  });

  it("no keyword match ends at end-other with no action request", async () => {
    const { alice } = await boot();
    const flow = await createFlow(alice.agent);
    const res = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: { ...EMAIL, subject: "Hello", text: "Nice weather" },
    });
    assert.equal(res.body.data.run.status, "done");
    assert.equal(res.body.data.steps.at(-1).nodeId, "end-other");
    assert.equal(actionRequests().length, 0);
  });

  it("a real connection needs confirmRealSend", async () => {
    const { alice } = await boot();
    connectorAuth = "oauth";
    const flow = await createFlow(alice.agent);
    const refused = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: EMAIL,
    });
    assert.equal(refused.status, 409);
    assert.equal(refused.body.error.code, "CONFIRMATION_REQUIRED");
    assert.equal(actionRequests().length, 0);
    assert.equal(await Run.countDocuments({}), 0);

    const allowed = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: EMAIL,
      confirmRealSend: true,
    });
    assert.equal(allowed.status, 200);
    assert.equal(allowed.body.data.run.status, "done");
    assert.equal(actionRequests().length, 1);
  });

  it("an action using someone else's connection fails and sends nothing", async () => {
    const { alice } = await boot();
    const flow = await createFlow(alice.agent, withConnection(TEMPLATE.flow, "conn_bob"));
    const res = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: EMAIL,
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.data.run.status, "failed");
    assert.equal(res.body.data.run.error.code, "NOT_FOUND");
    const failed = res.body.data.steps.at(-1);
    assert.equal(failed.nodeId, "reply-price");
    assert.equal(failed.error.code, "NOT_FOUND");
    assert.equal(actionRequests().length, 0);
  });

  it("a bad trigger field is refused before the run starts", async () => {
    const { alice } = await boot();
    const flow = withConnection(TEMPLATE.flow, "conn_gmail");
    flow.nodes.find((n) => n.id === "reply-price").config.fields.text = "{{trigger.nope}}";
    const res = await platform(alice.agent.post("/api/flows")).send({
      name: "x",
      nodes: flow.nodes,
      edges: flow.edges,
    });
    assert.equal(res.status, 400);
    assert.match(res.body.error.message, /trigger has no field "nope"/);
  });

  it("an unresolved reference fails the run and sends nothing", async () => {
    const { alice } = await boot();
    const flow = withConnection(TEMPLATE.flow, "conn_gmail");
    // The save-time check cannot know what an earlier node outputs; the engine does.
    flow.nodes.find((n) => n.id === "reply-price").config.fields.text = "{{cond-price.nope}}";
    const saved = await createFlow(alice.agent, flow);
    const res = await platform(alice.agent.post(`/api/flows/${saved.id}/runs`)).send({
      triggerData: EMAIL,
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.data.run.status, "failed");
    assert.equal(res.body.data.run.error.code, "UNRESOLVED_REFERENCE");
    assert.equal(res.body.data.steps.at(-1).nodeId, "reply-price");
    assert.equal(actionRequests().length, 0);
  });

  it("another user gets 404 for my run", async () => {
    const { alice, bob } = await boot();
    const flow = await createFlow(alice.agent);
    const res = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: EMAIL,
    });
    const runId = res.body.data.run.id;
    assert.equal((await bob.agent.get(`/api/runs/${runId}`)).status, 404);
  });

  it("deleting a flow removes it", async () => {
    const { alice } = await boot();
    const flow = await createFlow(alice.agent);
    const del = await platform(alice.agent.delete(`/api/flows/${flow.id}`));
    assert.equal(del.status, 200);
    assert.equal((await alice.agent.get(`/api/flows/${flow.id}`)).status, 404);
  });

  it("node types list email.reply with its fields", async () => {
    const { alice } = await boot();
    const res = await alice.agent.get("/api/node-types");
    assert.equal(res.status, 200);
    assert.deepEqual(
      res.body.data.nodeTypes.map((t) => t.type).sort(),
      ["action", "condition", "end", "trigger"],
    );
    const fields = res.body.data.actions.gmail["email.reply"].fields.map((f) => f.name);
    assert.ok(fields.includes("messageId") && fields.includes("text"));
    const templates = await alice.agent.get("/api/flow-templates");
    assert.equal(templates.body.data.templates[0].id, TEMPLATE.id);
  });

  it("a skill or connection written as a reference cannot dodge the confirmation", async () => {
    const { alice } = await boot();
    connectorAuth = "oauth";
    const flow = withConnection(TEMPLATE.flow, "conn_gmail");
    flow.nodes.find((n) => n.id === "reply-price").config.skill = "{{trigger.subject}}";
    const res = await platform(alice.agent.post("/api/flows")).send({
      name: "x",
      nodes: flow.nodes,
      edges: flow.edges,
    });
    assert.equal(res.status, 400);
    assert.match(res.body.error.message, /skill must be chosen, not a reference/);
    assert.equal(actionRequests().length, 0);
  });

  it("if the connections cannot be checked, nothing is sent", async () => {
    const { alice } = await boot();
    connectorAuth = "oauth";
    const flow = await createFlow(alice.agent);
    connectionsDown = true;
    const res = await platform(alice.agent.post(`/api/flows/${flow.id}/runs`)).send({
      triggerData: EMAIL,
    });
    assert.notEqual(res.status, 200);
    assert.equal(actionRequests().length, 0);
    assert.equal(await Run.countDocuments({}), 0);
  });
});
