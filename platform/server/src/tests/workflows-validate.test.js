import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { validateFlow } from "../workflows/validate.js";

function ok() {
  return {
    nodes: [
      { id: "trigger", type: "trigger", config: { source: "email" } },
      {
        id: "cond-price",
        type: "condition",
        config: { field: "{{trigger.subject}}", operator: "contains", value: "price" },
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
      { id: "end-yes", type: "end", config: { result: "sent" } },
      { id: "end-no", type: "end", config: { result: "ignored" } },
    ],
    edges: [
      { from: "trigger", to: "cond-price" },
      { from: "cond-price", branch: "true", to: "reply-price" },
      { from: "cond-price", branch: "false", to: "end-no" },
      { from: "reply-price", to: "end-yes" },
    ],
  };
}

// The trigger fields the Connector Service states for an email trigger
// (EmailMessage). The validator is given them rather than holding a list.
const TRIGGER_FIELDS = [
  "id",
  "thread_id",
  "sender",
  "to",
  "subject",
  "received_at",
  "unread",
  "text",
  "html",
  "cc",
  "attachments",
];

function problems(flow, opts) {
  return validateFlow(flow, { triggerFields: TRIGGER_FIELDS, ...opts }).join(" | ");
}

describe("validateFlow", () => {
  it("valid flow has no problems", () => {
    assert.deepEqual(validateFlow(ok()), []);
  });

  it("more than 50 nodes", () => {
    const flow = ok();
    for (let i = 0; i < 50; i++) {
      flow.nodes.push({ id: `end-x${i}`, type: "end", config: { result: "" } });
    }
    assert.match(problems(flow), /at most 50 nodes/);
  });

  it("bad node id and duplicate id", () => {
    const bad = ok();
    bad.nodes[3].id = "1 bad";
    assert.match(problems(bad), /node id/);
    const dup = ok();
    dup.nodes[4].id = "end-yes";
    assert.match(problems(dup), /duplicate/);
  });

  it("needs exactly one trigger, with id trigger", () => {
    const none = ok();
    none.nodes = none.nodes.filter((n) => n.type !== "trigger");
    none.edges = none.edges.filter((e) => e.from !== "trigger");
    // A flow being built may have none yet; it cannot run without one.
    assert.doesNotMatch(problems(none), /exactly one trigger/);
    assert.match(problems(none, { forRun: true }), /exactly one trigger/);

    const two = ok();
    two.nodes.push({ id: "trigger-2", type: "trigger", config: { source: "email" } });
    assert.match(problems(two), /exactly one trigger/);

    const renamed = ok();
    renamed.nodes[0].id = "start";
    renamed.edges[0].from = "start";
    assert.match(problems(renamed), /trigger.*id/);
  });

  it("unknown node type", () => {
    const flow = ok();
    flow.nodes[3].type = "teleport";
    assert.match(problems(flow), /unknown node type/);
  });

  it("edge to a missing node", () => {
    const flow = ok();
    flow.edges.push({ from: "reply-price", to: "nowhere" });
    assert.match(problems(flow), /unknown node/);
  });

  it("condition edges need branch true or false; others must not have one", () => {
    const a = ok();
    a.edges[1].branch = "maybe";
    assert.match(problems(a), /branch must be "true" or "false"/);
    const b = ok();
    b.edges[3].branch = "true";
    assert.match(problems(b), /must not have a branch/);
  });

  it("two edges from one node on the same branch", () => {
    const flow = ok();
    flow.edges.push({ from: "reply-price", to: "end-no" });
    assert.match(problems(flow), /one edge per branch/);
  });

  it("cycle", () => {
    const flow = ok();
    flow.nodes.push({
      id: "reply-loop",
      type: "action",
      config: { connectionId: "c", skill: "email.reply", fields: {} },
    });
    flow.edges = flow.edges.filter((e) => e.from !== "reply-price");
    flow.edges.push({ from: "reply-price", to: "reply-loop" });
    flow.edges.push({ from: "reply-loop", to: "reply-price" });
    assert.match(problems(flow), /cycle/);
  });

  it("empty keyword and unknown operator", () => {
    const empty = ok();
    empty.nodes[1].config.value = "  ";
    assert.match(problems(empty), /keyword/);
    const op = ok();
    op.nodes[1].config.operator = "matches";
    assert.match(problems(op), /operator/);
  });

  it("reference to an unknown node", () => {
    const flow = ok();
    flow.nodes[2].config.fields.text = "{{ghost.id}}";
    assert.match(problems(flow), /unknown node "ghost"/);
  });

  it("reference to an unknown trigger field", () => {
    const flow = ok();
    flow.nodes[2].config.fields.text = "{{trigger.nope}}";
    assert.match(problems(flow), /trigger has no field "nope"/);
  });

  it("reference to a node that runs later", () => {
    const flow = ok();
    flow.nodes[1].config.field = "{{reply-price.id}}";
    assert.match(problems(flow), /runs later|not upstream/);
  });

  it("forRun asks for a connection and a skill; a draft does not", () => {
    const flow = ok();
    flow.nodes[2].config.connectionId = "";
    flow.nodes[2].config.skill = "";
    assert.deepEqual(validateFlow(flow), []);
    const run = problems(flow, { forRun: true });
    assert.match(run, /choose a connection/);
    assert.match(run, /choose a skill/);
  });

  it("forRun allows a condition with only one outgoing branch", () => {
    const flow = ok();
    flow.edges = flow.edges.filter((e) => e.branch !== "false");
    assert.deepEqual(validateFlow(flow, { forRun: true }), []);
  });

  it("a connection or skill cannot be a reference", () => {
    const a = ok();
    a.nodes[2].config.connectionId = "{{trigger.id}}";
    assert.match(problems(a), /connection must be chosen, not a reference/);
    const b = ok();
    b.nodes[2].config.skill = "{{trigger.subject}}";
    assert.match(problems(b), /skill must be chosen, not a reference/);
  });

  it("a malformed reference is refused instead of being sent as text", () => {
    for (const text of [
      "Hi {{trigger}}",
      "Hi {{ trigger . from }}",
      "Hi {{trigger.sender}",
      "Hi {trigger.sender}}",
      "{{reply-price.message-id}}",
    ]) {
      const flow = ok();
      flow.nodes[2].config.fields.text = text;
      assert.match(problems(flow), /malformed reference/, text);
    }
  });

  it("single braces and valid references are fine", () => {
    const flow = ok();
    flow.nodes[2].config.fields.text = "Use {curly} braces, then {{trigger.sender}}";
    assert.deepEqual(validateFlow(flow), []);
  });

  it("an oversized flow is refused quickly, without the expensive checks", () => {
    const flow = ok();
    for (let i = 0; i < 1900; i++) {
      flow.nodes.push({ id: `end-x${i}`, type: "end", config: { result: "" } });
      flow.edges.push({ from: i === 0 ? "reply-price" : `end-x${i - 1}`, to: `end-x${i}` });
    }
    const started = performance.now();
    const found = validateFlow(flow);
    const elapsed = performance.now() - started;
    assert.match(found.join(" | "), /at most 50 nodes/);
    assert.ok(elapsed < 200, `took ${Math.round(elapsed)} ms`);
  });

  it("too many edges is refused", () => {
    const flow = ok();
    for (let i = 0; i < 101; i++) flow.edges.push({ from: "reply-price", to: "end-yes" });
    assert.match(problems(flow), /at most 100 edges/);
  });
});
