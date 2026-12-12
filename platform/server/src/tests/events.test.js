import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { ConnectionOwner } from "../models/ConnectionOwner.js";
import { Event } from "../models/Event.js";
import { Session } from "../models/Session.js";
import { User } from "../models/User.js";
import { verifySignature } from "../events/verify.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";
const WEBHOOK_SECRET = "test-webhook-secret-value-32chars!!";

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

function sign(body, secret = WEBHOOK_SECRET, t = Math.floor(Date.now() / 1000)) {
  const rawText = typeof body === "string" ? body : JSON.stringify(body);
  const raw = Buffer.from(rawText, "utf8");
  const v1 = createHmac("sha256", secret)
    .update(`${t}.`)
    .update(raw)
    .digest("hex");
  return {
    raw,
    rawText,
    header: `t=${t},v1=${v1}`,
  };
}

async function postEvent(app, payload, { secret = WEBHOOK_SECRET, t, mutateRaw } = {}) {
  const signed = sign(payload, secret, t ?? Math.floor(Date.now() / 1000));
  let body = signed.rawText;
  if (mutateRaw) body = mutateRaw(body);
  return request(app)
    .post("/api/events/connector")
    .set("Content-Type", "application/json")
    .set("Connector-Signature", signed.header)
    .send(body);
}

describe("events", () => {
  let app;

  before(async () => {
    assertTestDatabase(TEST_URI);
    await mongoose.connect(TEST_URI);
    app = createApp({
      port: 5300,
      clientOrigin: "http://localhost:5174",
      mongodbUri: TEST_URI,
      connectorServiceUrl: "http://127.0.0.1:5100",
      connectorProductSecret: "unused",
      connectorWebhookSecret: WEBHOOK_SECRET,
      nodeEnv: "test",
    });
  });

  beforeEach(async () => {
    await Promise.all([
      User.deleteMany({}),
      Session.deleteMany({}),
      ConnectionOwner.deleteMany({}),
      Event.deleteMany({}),
    ]);
  });

  after(async () => {
    await mongoose.disconnect();
  });

  async function register(email) {
    const agent = request.agent(app);
    const res = await platform(agent.post("/api/auth/register")).send({
      email,
      password: "password1234",
    });
    assert.equal(res.status, 201);
    return { agent, userId: res.body.data.user.id };
  }

  it("verifySignature accepts good and refuses bad/stale", () => {
    const body = Buffer.from('{"id":"1"}');
    const now = 1_700_000_000;
    const { header } = (() => {
      const t = now;
      const v1 = createHmac("sha256", WEBHOOK_SECRET)
        .update(`${t}.`)
        .update(body)
        .digest("hex");
      return { header: `t=${t},v1=${v1}` };
    })();
    assert.equal(verifySignature(WEBHOOK_SECRET, body, header, now), true);
    assert.equal(verifySignature("wrong", body, header, now), false);
    assert.equal(verifySignature(WEBHOOK_SECRET, body, header, now + 301), false);
    assert.equal(verifySignature(WEBHOOK_SECRET, body, null, now), false);
  });

  it("good signature → 204 and stored", async () => {
    const { userId } = await register("ev1@example.com");
    const payload = {
      id: "evt_good_1",
      type: "message.received",
      createdAt: "2026-01-01T12:00:00.000Z",
      connectionId: "conn_1",
      connector: "slack",
      reference: userId,
      data: { channelId: "C1", text: "hi", html: "<b>hi</b>" },
    };
    const res = await postEvent(app, payload);
    assert.equal(res.status, 204);
    const row = await Event.findOne({ id: "evt_good_1" }).lean();
    assert.ok(row);
    assert.equal(String(row.userId), userId);
    assert.equal(row.data.html, undefined);
    assert.equal(row.data.text, "hi");
  });

  it("wrong secret, changed byte, stale t, missing header → 401 and nothing stored", async () => {
    const { userId } = await register("ev2@example.com");
    const payload = {
      id: "evt_bad_1",
      type: "message.received",
      createdAt: "2026-01-01T12:00:00.000Z",
      connectionId: "conn_1",
      connector: "slack",
      reference: userId,
      data: {},
    };
    const wrong = await postEvent(app, payload, {
      secret: "other-secret-other-secret-xxxx",
    });
    // signed with wrong secret but send body with header from wrong secret — wait,
    // postEvent signs with provided secret, so verification against server secret fails.
    assert.equal(wrong.status, 401);

    const signed = sign(payload);
    const tampered = await request(app)
      .post("/api/events/connector")
      .set("Content-Type", "application/json")
      .set("Connector-Signature", signed.header)
      .send(signed.rawText.replace("evt_bad_1", "evt_bad_X"));
    assert.equal(tampered.status, 401);

    const staleT = Math.floor(Date.now() / 1000) - 400;
    const stale = await postEvent(app, payload, { t: staleT });
    assert.equal(stale.status, 401);

    const missing = await request(app)
      .post("/api/events/connector")
      .set("Content-Type", "application/json")
      .send(signed.rawText);
    assert.equal(missing.status, 401);

    assert.equal(await Event.countDocuments({}), 0);
  });

  it("same id twice (also concurrently) → 204 both, one row", async () => {
    const { userId } = await register("ev3@example.com");
    const payload = {
      id: "evt_dup_1",
      type: "mail.received",
      createdAt: "2026-01-01T12:00:00.000Z",
      connectionId: "conn_1",
      connector: "gmail",
      reference: userId,
      data: { subject: "Hi" },
    };
    const [a, b] = await Promise.all([
      postEvent(app, payload),
      postEvent(app, payload),
    ]);
    assert.equal(a.status, 204);
    assert.equal(b.status, 204);
    assert.equal(await Event.countDocuments({ id: "evt_dup_1" }), 1);
  });

  it("owner by ConnectionOwner when reference missing; unknown owner not stored", async () => {
    const { userId } = await register("ev4@example.com");
    await ConnectionOwner.create({
      connectionId: "conn_fake_1",
      userId,
    });

    const owned = {
      id: "evt_owner_1",
      type: "contact.created",
      createdAt: "2026-01-01T12:00:00.000Z",
      connectionId: "conn_fake_1",
      connector: "hubspot",
      reference: null,
      data: { id: "c1" },
    };
    const res1 = await postEvent(app, owned);
    assert.equal(res1.status, 204);
    assert.ok(await Event.findOne({ id: "evt_owner_1" }));

    const orphan = {
      id: "evt_orphan_1",
      type: "contact.created",
      createdAt: "2026-01-01T12:00:00.000Z",
      connectionId: "conn_unknown",
      connector: "hubspot",
      reference: null,
      data: {},
    };
    const res2 = await postEvent(app, orphan);
    assert.equal(res2.status, 204);
    assert.equal(await Event.findOne({ id: "evt_orphan_1" }), null);
  });

  it("GET /api/events shows only own, newest first, limit capped at 100", async () => {
    const a = await register("eva@example.com");
    const b = await register("evb@example.com");

    const mk = (id, userId, createdAt) => ({
      id,
      type: "message.received",
      connector: "slack",
      connectionId: "c1",
      userId,
      createdAt: new Date(createdAt),
      data: {},
    });
    await Event.insertMany([
      mk("e1", a.userId, "2026-01-01T10:00:00.000Z"),
      mk("e2", a.userId, "2026-01-01T12:00:00.000Z"),
      mk("e3", b.userId, "2026-01-01T13:00:00.000Z"),
    ]);

    const res = await a.agent.get("/api/events?limit=1000");
    assert.equal(res.status, 200);
    assert.equal(res.body.data.events.length, 2);
    assert.deepEqual(
      res.body.data.events.map((e) => e.id),
      ["e2", "e1"],
    );
  });
});
