import assert from "node:assert/strict";
import { after, before, beforeEach, describe, it } from "node:test";
import mongoose from "mongoose";
import request from "supertest";
import { createApp } from "../app.js";
import { assertTestDatabase } from "../config.js";
import { User } from "../models/User.js";
import { Session } from "../models/Session.js";

const TEST_URI = "mongodb://127.0.0.1:27017/connector_platform_test";

const config = {
  port: 5300,
  clientOrigin: "http://localhost:5174",
  mongodbUri: TEST_URI,
  connectorServiceUrl: "http://127.0.0.1:5100",
  connectorProductSecret: "test-secret",
  connectorWebhookSecret: "test-webhook",
  nodeEnv: "test",
};

function platform(agent) {
  return agent.set("X-Requested-With", "platform");
}

describe("auth", () => {
  let app;

  before(async () => {
    assertTestDatabase(TEST_URI);
    await mongoose.connect(TEST_URI);
    app = createApp(config);
  });

  beforeEach(async () => {
    await Promise.all([User.deleteMany({}), Session.deleteMany({})]);
  });

  after(async () => {
    await mongoose.disconnect();
  });

  it("register then me includes role", async () => {
    const agent = request.agent(app);
    const reg = await platform(agent.post("/api/auth/register")).send({
      email: "ada@example.com",
      password: "password1234",
      role: "super_admin",
    });
    assert.equal(reg.status, 201);
    assert.equal(reg.body.ok, true);
    assert.equal(reg.body.data.user.email, "ada@example.com");
    assert.equal(reg.body.data.user.role, "super_admin");
    assert.ok(reg.body.data.user.id);
    assert.equal(reg.body.data.user.passwordHash, undefined);

    const me = await agent.get("/api/auth/me");
    assert.equal(me.status, 200);
    assert.equal(me.body.data.user.role, "super_admin");
    assert.equal(me.body.data.user.email, "ada@example.com");
    assert.equal(JSON.stringify(me.body).includes("password"), false);
  });

  it("register with client_admin and omitted role defaults to client_admin", async () => {
    const a = await platform(request(app).post("/api/auth/register")).send({
      email: "client@example.com",
      password: "password1234",
      role: "client_admin",
    });
    assert.equal(a.body.data.user.role, "client_admin");

    const b = await platform(request(app).post("/api/auth/register")).send({
      email: "default@example.com",
      password: "password1234",
    });
    assert.equal(b.body.data.user.role, "client_admin");
  });

  it("invalid role → INVALID_INPUT", async () => {
    const res = await platform(request(app).post("/api/auth/register")).send({
      email: "x@example.com",
      password: "password1234",
      role: "owner",
    });
    assert.equal(res.status, 400);
    assert.equal(res.body.error.code, "INVALID_INPUT");
  });

  it("duplicate email → EMAIL_TAKEN", async () => {
    await platform(request(app).post("/api/auth/register")).send({
      email: "dup@example.com",
      password: "password1234",
    });
    const res = await platform(request(app).post("/api/auth/register")).send({
      email: "dup@example.com",
      password: "password1234",
    });
    assert.equal(res.status, 409);
    assert.equal(res.body.error.code, "EMAIL_TAKEN");
  });

  it("wrong password and unknown email give the same UNAUTHORIZED message", async () => {
    await platform(request(app).post("/api/auth/register")).send({
      email: "known@example.com",
      password: "password1234",
    });

    const wrong = await platform(request(app).post("/api/auth/login")).send({
      email: "known@example.com",
      password: "wrong-password",
    });
    const unknown = await platform(request(app).post("/api/auth/login")).send({
      email: "missing@example.com",
      password: "password1234",
    });

    assert.equal(wrong.status, 401);
    assert.equal(unknown.status, 401);
    assert.equal(wrong.body.error.code, "UNAUTHORIZED");
    assert.equal(unknown.body.error.code, "UNAUTHORIZED");
    assert.equal(wrong.body.error.message, unknown.body.error.message);
  });

  it("logout ends the session", async () => {
    const agent = request.agent(app);
    await platform(agent.post("/api/auth/register")).send({
      email: "out@example.com",
      password: "password1234",
    });
    const me1 = await agent.get("/api/auth/me");
    assert.equal(me1.status, 200);

    const logout = await platform(agent.post("/api/auth/logout")).send({});
    assert.equal(logout.status, 200);

    const me2 = await agent.get("/api/auth/me");
    assert.equal(me2.status, 401);
  });

  it("POST without X-Requested-With: platform → FORBIDDEN", async () => {
    const res = await request(app).post("/api/auth/login").send({
      email: "a@example.com",
      password: "password1234",
    });
    assert.equal(res.status, 403);
    assert.equal(res.body.error.code, "FORBIDDEN");
  });

  it("non-string email such as {$ne:null} → INVALID_INPUT", async () => {
    const res = await platform(request(app).post("/api/auth/login")).send({
      email: { $ne: null },
      password: "password1234",
    });
    assert.equal(res.status, 400);
    assert.equal(res.body.error.code, "INVALID_INPUT");
  });

  it("no password hash in any reply", async () => {
    const agent = request.agent(app);
    const reg = await platform(agent.post("/api/auth/register")).send({
      email: "hash@example.com",
      password: "password1234",
    });
    const login = await platform(agent.post("/api/auth/login")).send({
      email: "hash@example.com",
      password: "password1234",
    });
    const me = await agent.get("/api/auth/me");
    for (const body of [reg.body, login.body, me.body]) {
      const raw = JSON.stringify(body);
      assert.equal(raw.includes("passwordHash"), false);
      assert.equal(raw.includes("scrypt"), false);
    }
  });
});
