import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { runFlow } from "../workflows/engine.js";
import { NODE_TYPES } from "../workflows/nodeTypes.js";

function flow(overrides = {}) {
  return {
    nodes: [
      { id: "trigger", type: "trigger", config: { source: "email" } },
      {
        id: "cond-price",
        type: "condition",
        config: {
          field: "{{trigger.subject}} {{trigger.text}}",
          operator: "contains",
          value: "price",
        },
      },
      {
        id: "reply-price",
        type: "action",
        config: {
          connectionId: "conn_1",
          skill: "email.reply",
          fields: { messageId: "{{trigger.id}}", text: "Hi {{trigger.sender}}" },
        },
      },
      { id: "end-yes", type: "end", config: { result: "sent {{reply-price.id}}" } },
      { id: "end-no", type: "end", config: { result: "ignored" } },
    ],
    edges: [
      { from: "trigger", to: "cond-price" },
      { from: "cond-price", branch: "true", to: "reply-price" },
      { from: "cond-price", branch: "false", to: "end-no" },
      { from: "reply-price", to: "end-yes" },
    ],
    ...overrides,
  };
}

const EMAIL = {
  id: "FAKE-M3",
  sender: "meera@example.com",
  subject: "Pro plan",
  text: "What is the PRICE?",
};

function harness(runActionImpl) {
  const steps = [];
  const calls = [];
  return {
    steps,
    calls,
    runAction: async (args) => {
      calls.push(args);
      return runActionImpl ? runActionImpl(args) : { id: "R1" };
    },
    saveStep: async (step) => {
      steps.push(step);
    },
  };
}

async function run(f, triggerData, h, extra = {}) {
  return runFlow({
    flow: f,
    runId: "run1234567",
    triggerData,
    runAction: h.runAction,
    saveStep: h.saveStep,
    ...extra,
  });
}

describe("node types", () => {
  it("has exactly the five types", () => {
    assert.deepEqual(Object.keys(NODE_TYPES).sort(), [
      "action",
      "agent",
      "condition",
      "end",
      "trigger",
    ]);
  });
});

describe("runFlow", () => {
  it("walks trigger → condition(true) → action → end", async () => {
    const h = harness();
    const result = await run(flow(), EMAIL, h);
    assert.equal(result.status, "done");
    assert.deepEqual(
      h.steps.map((s) => s.nodeId),
      ["trigger", "cond-price", "reply-price", "end-yes"],
    );
    assert.deepEqual(
      h.steps.map((s) => s.seq),
      [1, 2, 3, 4],
    );
    assert.deepEqual(h.steps[0].output, EMAIL);
    assert.equal(h.steps[1].branch, "true");
    assert.equal(result.result, "sent R1");
  });

  it("the false branch skips the action", async () => {
    const h = harness();
    const result = await run(flow(), { ...EMAIL, text: "hello" , subject: "hi"}, h);
    assert.equal(result.status, "done");
    assert.deepEqual(
      h.steps.map((s) => s.nodeId),
      ["trigger", "cond-price", "end-no"],
    );
    assert.equal(h.calls.length, 0);
    assert.equal(result.result, "ignored");
  });

  it("contains is case-insensitive, not contains inverts, equals is exact after trimming", async () => {
    const cases = [
      ["contains", "price", "Big PRICE here", "true"],
      ["not contains", "price", "Big PRICE here", "false"],
      ["not contains", "price", "nothing", "true"],
      ["equals", "hello", "  Hello ", "true"],
      ["equals", "hello", "hello there", "false"],
    ];
    for (const [operator, value, text, branch] of cases) {
      const f = flow();
      f.nodes[1].config = { field: text, operator, value };
      const h = harness();
      await run(f, EMAIL, h);
      assert.equal(h.steps[1].branch, branch, `${operator} ${value} on "${text}"`);
    }
  });

  it("the action resolves references and passes the idempotency key", async () => {
    const h = harness();
    await run(flow(), EMAIL, h);
    assert.deepEqual(h.calls, [
      {
        connectionId: "conn_1",
        skill: "email.reply",
        payload: { messageId: "FAKE-M3", text: "Hi meera@example.com" },
        idempotencyKey: "run1234567-reply-price",
      },
    ]);
  });

  it("an unresolved reference fails the step, keeps earlier steps, calls nothing", async () => {
    const f = flow();
    f.nodes[2].config.fields.text = "{{trigger.nope}}";
    const h = harness();
    const result = await run(f, EMAIL, h);
    assert.equal(result.status, "failed");
    assert.equal(result.error.code, "UNRESOLVED_REFERENCE");
    assert.equal(h.calls.length, 0);
    const last = h.steps[h.steps.length - 1];
    assert.equal(last.nodeId, "reply-price");
    assert.equal(last.error.code, "UNRESOLVED_REFERENCE");
    assert.deepEqual(
      h.steps.slice(0, 2).map((s) => s.nodeId),
      ["trigger", "cond-price"],
    );
  });

  it("a runAction error fails the run with its code", async () => {
    const h = harness(() => {
      throw Object.assign(new Error("no such connection"), { code: "NOT_FOUND" });
    });
    const result = await run(flow(), EMAIL, h);
    assert.equal(result.status, "failed");
    assert.equal(result.error.code, "NOT_FOUND");
    assert.equal(h.steps[h.steps.length - 1].error.code, "NOT_FOUND");
  });

  it("an error without a code is reported as STEP_FAILED", async () => {
    const h = harness(() => {
      throw new Error("boom");
    });
    const result = await run(flow(), EMAIL, h);
    assert.equal(result.error.code, "STEP_FAILED");
  });

  it("email text that looks like a reference is sent literally", async () => {
    const h = harness();
    const f = flow();
    f.nodes[2].config.fields.text = "{{trigger.text}}";
    await run(f, { ...EMAIL, text: "price {{trigger.sender}}" }, h);
    assert.equal(h.calls[0].payload.text, "price {{trigger.sender}}");
  });

  it("a loop that bypassed validation stops at maxSteps", async () => {
    const f = flow();
    f.edges = [
      { from: "trigger", to: "cond-price" },
      { from: "cond-price", branch: "true", to: "cond-price" },
    ];
    const h = harness();
    const result = await run(f, EMAIL, h, { maxSteps: 5 });
    assert.equal(result.status, "failed");
    assert.equal(result.error.code, "STEP_LIMIT");
    assert.equal(h.steps.length, 5);
  });

  it("a condition with no edge on its branch ends the run as done", async () => {
    const f = flow();
    f.edges = f.edges.filter((e) => e.branch !== "false");
    const h = harness();
    const result = await run(f, { ...EMAIL, subject: "x", text: "y" }, h);
    assert.equal(result.status, "done");
    assert.equal(h.steps.length, 2);
  });

  it("saveStep finishes before the next node starts", async () => {
    const log = [];
    const result = await runFlow({
      flow: flow(),
      runId: "run1234567",
      triggerData: EMAIL,
      runAction: async () => {
        log.push("action");
        return { id: "R1" };
      },
      saveStep: async (step) => {
        await new Promise((r) => setTimeout(r, 20));
        log.push(`saved ${step.nodeId}`);
      },
    });
    assert.equal(result.status, "done");
    assert.deepEqual(log, [
      "saved trigger",
      "saved cond-price",
      "action",
      "saved reply-price",
      "saved end-yes",
    ]);
  });
});
