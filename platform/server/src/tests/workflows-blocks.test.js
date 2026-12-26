import assert from "node:assert/strict";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { createConnectorClient } from "../connector/client.js";
import { resetCatalogCache } from "../connector/catalog.js";
import { Flow } from "../models/Flow.js";
import { NodeDefinition } from "../models/NodeDefinition.js";
import { ProviderSetting } from "../models/ProviderSetting.js";
import { Session } from "../models/Session.js";
import { User } from "../models/User.js";
import { BUILTIN_BLOCKS, cleanBlock } from "../workflows/blocks.js";
import { TEMPLATES } from "../workflows/templates.js";
import { startStubService } from "./stubService.js";
import { CATALOG_FIXTURE } from "./catalogFixture.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";
const SECRET = "blocks-test-secret";

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

const ESCALATE_BLOCK = {
  key: "escalated",
  executor: "end",
  label: "Escalated",
  description: "Finish and mark the email as escalated",
  icon: "bell",
  color: "amber",
  order: 95,
  fields: [{ name: "result", label: "Why", default: "Escalated to a person" }],
};

describe("workflow blocks", () => {
  let stub;
  let catalogDown;

  before(async () => {
    assertTestDatabase(TEST_URI);
    await mongoose.connect(TEST_URI);
  });

  beforeEach(async () => {
    resetCatalogCache();
    catalogDown = false;
    await Promise.all([
      User.deleteMany({}),
      Session.deleteMany({}),
      Flow.deleteMany({}),
      NodeDefinition.deleteMany({}),
      ProviderSetting.deleteMany({}),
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

  async function boot() {
    stub = await startStubService({
      handlers: {
        "GET /v1/connectors": () =>
          catalogDown
            ? {
                status: 503,
                payload: { ok: false, error: { code: "DOWN", message: "down", retryable: true } },
              }
            : { payload: { ok: true, data: CATALOG_FIXTURE } },
        "GET /v1/connections": () => ({ payload: { ok: true, data: { connections: [] } } }),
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
    async function signUp(email, role) {
      const agent = request.agent(app);
      await platform(agent.post("/api/auth/register")).send({
        email,
        password: "password1234",
        role,
      });
      return agent;
    }
    const admin = await signUp(`admin-${Date.now()}@example.com`, "super_admin");
    const user = await signUp(`user-${Date.now()}@example.com`);
    return { app, admin, user };
  }

  it("seeds the built-in blocks on first read, and every user can read them", async () => {
    const { user } = await boot();
    const res = await user.get("/api/blocks");
    assert.equal(res.status, 200);
    const keys = res.body.data.blocks.map((b) => b.key);
    for (const b of BUILTIN_BLOCKS) assert.ok(keys.includes(b.key), b.key);
    assert.ok(res.body.data.blocks.every((b) => b.builtin));
    assert.ok(res.body.data.icons.includes("mail"));
  });

  it("the built-ins pass the same checks an admin's block must pass", () => {
    for (const b of BUILTIN_BLOCKS) {
      const { problems } = cleanBlock(b, { existing: { key: b.key, executor: b.executor } });
      assert.deepEqual(problems, [], b.key);
    }
  });

  it("node types include the blocks and the apps, for the editor's picker", async () => {
    const { user } = await boot();
    const res = await user.get("/api/node-types");
    assert.equal(res.status, 200);
    const keys = res.body.data.blocks.map((b) => b.key);
    assert.deepEqual(keys.sort(), ["agent", "condition", "end", "trigger"]);
    const gmail = res.body.data.providers.find((p) => p.id === "gmail");
    assert.equal(gmail.label, "Gmail");
    const reply = gmail.operations.find((o) => o.skill === "email.reply");
    assert.deepEqual(
      { label: reply.label, group: reply.group, writes: reply.writes, enabled: reply.enabled },
      { label: "Reply to an email", group: "Email", writes: true, enabled: true },
    );
    const jira = res.body.data.providers.find((p) => p.id === "jira");
    assert.ok(jira.operations.some((o) => o.group === "Issue type"));
    // Language models are listed too, marked, for the AI section of the picker.
    const models = res.body.data.providers.filter((p) => p.kind === "llm").map((p) => p.id);
    assert.deepEqual(models, ["anthropic", "openai", "gemini"]);
    assert.equal(gmail.kind, "email");
  });

  it("drops the old built-in action blocks; actions are offered per app now", async () => {
    const { user } = await boot();
    await NodeDefinition.create({
      key: "reply-email",
      executor: "action",
      label: "Reply to email",
      builtin: true,
    });
    const keys = (await user.get("/api/blocks")).body.data.blocks.map((b) => b.key);
    assert.ok(!keys.includes("reply-email"));
  });

  it("only a super admin can change blocks or apps", async () => {
    const { user } = await boot();
    assert.equal((await platform(user.post("/api/admin/blocks")).send(ESCALATE_BLOCK)).status, 403);
    assert.equal((await platform(user.put("/api/admin/blocks/end")).send({ label: "x" })).status, 403);
    assert.equal((await platform(user.delete("/api/admin/blocks/end"))).status, 403);
    assert.equal((await platform(user.put("/api/admin/providers/gmail")).send({})).status, 403);
  });

  it("an admin creates a logic block, and it shows for everyone", async () => {
    const { admin, user } = await boot();
    const made = await platform(admin.post("/api/admin/blocks")).send(ESCALATE_BLOCK);
    assert.equal(made.status, 201, JSON.stringify(made.body));
    assert.equal(made.body.data.block.builtin, false);
    const list = (await user.get("/api/blocks")).body.data.blocks;
    assert.ok(list.some((b) => b.key === "escalated"));
    const again = await platform(admin.post("/api/admin/blocks")).send(ESCALATE_BLOCK);
    assert.equal(again.status, 409);
  });

  it("refuses blocks that do not fit their executor", async () => {
    const { admin } = await boot();
    const cases = [
      [{ ...ESCALATE_BLOCK, key: "Bad Key" }, /Key/],
      [{ ...ESCALATE_BLOCK, key: "end" }, /reserved/],
      [{ ...ESCALATE_BLOCK, key: "t2", executor: "trigger" }, /Executor/],
      [{ ...ESCALATE_BLOCK, key: "a2", executor: "action" }, /Executor/],
      [{ ...ESCALATE_BLOCK, key: "x2", fields: [{ name: "nope" }] }, /no such setting/],
      [{ ...ESCALATE_BLOCK, key: "x4", icon: "dragon" }, /Icon/],
      [
        {
          key: "x5",
          executor: "condition",
          label: "Equals",
          fields: [{ name: "operator", options: ["equals", "regex"] }],
        },
        /options must be some of/,
      ],
      [{ ...ESCALATE_BLOCK, key: "x6", connector: "slack" }, /Only action blocks/],
    ];
    for (const [body, message] of cases) {
      const res = await platform(admin.post("/api/admin/blocks")).send(body);
      assert.equal(res.status, 400, `${JSON.stringify(body)} → ${res.status}`);
      assert.match(res.body.error.message, message);
    }
  });

  it("a condition block can narrow the operators and preset them", async () => {
    const { admin } = await boot();
    const res = await platform(admin.post("/api/admin/blocks")).send({
      key: "from-vip",
      executor: "condition",
      label: "From a VIP",
      icon: "user",
      color: "rose",
      fields: [
        { name: "field", default: "{{trigger.sender}}", hidden: true },
        { name: "operator", options: ["equals", "contains"], default: "equals" },
        { name: "value", label: "VIP address" },
      ],
    });
    assert.equal(res.status, 201, JSON.stringify(res.body));
    assert.deepEqual(res.body.data.block.fields[1].options, ["equals", "contains"]);
  });

  it("edits stick (the seed never overwrites them) and a built-in can be reset", async () => {
    const { admin } = await boot();
    const edited = await platform(admin.put("/api/admin/blocks/end")).send({
      label: "Finish",
      icon: "flag",
      color: "rose",
      fields: [{ name: "result", label: "Outcome" }],
    });
    assert.equal(edited.status, 200, JSON.stringify(edited.body));
    const list = (await admin.get("/api/blocks")).body.data.blocks;
    assert.equal(list.find((b) => b.key === "end").label, "Finish");
    const reset = await platform(admin.post("/api/admin/blocks/end/reset")).send({});
    assert.equal(reset.body.data.block.label, "End");
  });

  it("the trigger cannot be disabled and a built-in cannot be deleted", async () => {
    const { admin } = await boot();
    const off = await platform(admin.put("/api/admin/blocks/trigger")).send({
      label: "New email",
      enabled: false,
    });
    assert.equal(off.status, 400);
    const del = await platform(admin.delete("/api/admin/blocks/condition"));
    assert.equal(del.status, 400);
  });

  it("deleting a block leaves flows that use it working", async () => {
    const { admin } = await boot();
    await platform(admin.post("/api/admin/blocks")).send(ESCALATE_BLOCK);
    const flow = structuredClone(TEMPLATES.find((t) => t.id === "auto-acknowledge").flow);
    flow.nodes = flow.nodes.filter((n) => n.type === "trigger");
    flow.nodes.push({
      id: "escalated-1",
      type: "end",
      block: "escalated",
      name: "Escalated",
      config: { result: "Escalated to a person" },
      position: { x: 0, y: 0 },
    });
    flow.edges = [{ from: "trigger", to: "escalated-1" }];
    const made = await platform(admin.post("/api/flows")).send({ name: "N", ...flow });
    assert.equal(made.status, 201, JSON.stringify(made.body));
    assert.equal(made.body.data.flow.nodes.find((n) => n.id === "escalated-1").block, "escalated");

    assert.equal((await platform(admin.delete("/api/admin/blocks/escalated"))).status, 200);
    const got = await admin.get(`/api/flows/${made.body.data.flow.id}`);
    const saved = await platform(admin.put(`/api/flows/${made.body.data.flow.id}`)).send(got.body.data.flow);
    assert.equal(saved.status, 200, JSON.stringify(saved.body));
  });

  it("an admin renames an app, hides an operation and presets an operation's field", async () => {
    const { admin, user } = await boot();
    const res = await platform(admin.put("/api/admin/providers/gmail")).send({
      label: "Company Gmail",
      color: "rose",
      order: 5,
      enabled: true,
      operations: [
        { skill: "email.listNew", enabled: false },
        {
          skill: "email.reply",
          label: "Reply",
          fields: [{ name: "messageId", default: "{{trigger.id}}", hidden: true }],
        },
      ],
    });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    const gmail = (await user.get("/api/node-types")).body.data.providers.find((p) => p.id === "gmail");
    assert.equal(gmail.label, "Company Gmail");
    assert.equal(gmail.operations.find((o) => o.skill === "email.listNew").enabled, false);
    const reply = gmail.operations.find((o) => o.skill === "email.reply");
    assert.equal(reply.label, "Reply");
    assert.equal(reply.fields[0].hidden, true);
    // An operation with no setting falls back to its seeded label.
    assert.equal(gmail.operations.find((o) => o.skill === "email.send").label, "Send an email");

    const reset = await platform(admin.post("/api/admin/providers/gmail/reset")).send({});
    assert.equal(reset.body.data.provider.label, "Gmail");
  });

  it("refuses app settings that do not fit the catalog", async () => {
    const { admin } = await boot();
    const cases = [
      [{ operations: [{ skill: "email.draft" }] }, /no operation "email.draft"/],
      [
        { operations: [{ skill: "email.reply", fields: [{ name: "nope" }] }] },
        /no such input/,
      ],
      [
        { operations: [{ skill: "email.reply", fields: [{ name: "text", hidden: true }] }] },
        /default before hiding/,
      ],
      [{ color: "chartreuse" }, /Colour/],
    ];
    for (const [body, message] of cases) {
      const res = await platform(admin.put("/api/admin/providers/gmail")).send(body);
      assert.equal(res.status, 400, `${JSON.stringify(body)} → ${res.status}`);
      assert.match(res.body.error.message, message);
    }
    const unknown = await platform(admin.put("/api/admin/providers/myspace")).send({});
    assert.equal(unknown.status, 400);
  });

  it("an action step keeps its app on save", async () => {
    const { admin } = await boot();
    const flow = structuredClone(TEMPLATES.find((t) => t.id === "auto-acknowledge").flow);
    flow.nodes = flow.nodes.filter((n) => n.type === "trigger");
    flow.nodes.push({
      id: "gmail-1",
      type: "action",
      provider: "gmail",
      name: "Reply to an email",
      config: { connectionId: "", skill: "email.reply", fields: {} },
      position: { x: 0, y: 0 },
    });
    flow.edges = [{ from: "trigger", to: "gmail-1" }];
    const made = await platform(admin.post("/api/flows")).send({ name: "P", ...flow });
    assert.equal(made.status, 201, JSON.stringify(made.body));
    assert.equal(made.body.data.flow.nodes.find((n) => n.id === "gmail-1").provider, "gmail");
  });

  it("without the catalog, blocks still list and apps come back empty", async () => {
    const { user } = await boot();
    catalogDown = true;
    const res = await user.get("/api/blocks");
    assert.equal(res.status, 200);
    assert.ok(res.body.data.blocks.length >= 3);
    assert.deepEqual(res.body.data.providers, []);
  });
});
