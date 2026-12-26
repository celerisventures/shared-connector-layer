import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buildTools, runAgent } from "../workflows/agent.js";
import { runFlow } from "../workflows/engine.js";
import { validateFlow } from "../workflows/validate.js";

const SEND = {
  connector: "gmail",
  accountLabel: "me@example.com",
  writes: true,
  fields: [
    { name: "to", type: "list", required: true },
    { name: "subject", type: "text", required: true },
    { name: "text", type: "longtext", required: true },
  ],
};
const SEARCH = { connector: "gmail", accountLabel: null, writes: false, fields: [{ name: "sender", type: "text", required: false, note: "Who sent it" }] };

function describeAction({ skill }) {
  if (skill === "email.send") return SEND;
  if (skill === "email.list") return SEARCH;
  throw Object.assign(new Error("not allowed"), { code: "ACTION_NOT_ALLOWED" });
}

/** A scripted model: each call to chat.complete returns the next reply. */
function harness(replies, tools = {}) {
  const calls = [];
  const runAction = async (args) => {
    calls.push(args);
    if (args.skill === "chat.complete") {
      const next = replies.shift();
      if (!next) throw new Error("the model was called too often");
      return { usage: { input_tokens: 10, output_tokens: 2 }, model: "m-1", tool_calls: [], text: "", ...next };
    }
    const impl = tools[args.skill];
    if (!impl) throw new Error(`no tool ${args.skill}`);
    return impl(args.payload);
  };
  return { calls, ctx: { runAction, describeAction, runId: "run1abcd", nodeId: "agent-1" } };
}

const BASE = { connectionId: "llm_1", model: "m-1", prompt: "Handle this email" };

describe("AI agent step", () => {
  it("answers in one turn without tools", async () => {
    const { calls, ctx } = harness([{ text: "All good" }]);
    const out = await runAgent(BASE, ctx);
    assert.equal(out.text, "All good");
    assert.equal(out.turns, 1);
    assert.deepEqual(out.usage, { inputTokens: 10, outputTokens: 2 });
    assert.deepEqual(calls[0].payload.messages, [{ role: "user", text: "Handle this email" }]);
    assert.equal(calls[0].payload.tools, undefined);
  });

  it("runs the tools the model asks for and sends the results back", async () => {
    const { calls, ctx } = harness(
      [
        { text: "Searching", tool_calls: [{ id: "c1", name: "gmail_email_list", input: { sender: "a@b.c" } }] },
        { text: "Found 2 emails" },
      ],
      { "email.list": (p) => ({ items: [{ id: 1 }, { id: 2 }], asked: p }) },
    );
    const out = await runAgent({ ...BASE, tools: [{ connectionId: "g1", skill: "email.list" }] }, ctx);
    assert.equal(out.text, "Found 2 emails");
    assert.equal(out.turns, 2);
    assert.equal(out.toolCalls[0].tool, "Gmail: Search emails");
    assert.equal(out.toolCalls[0].ok, true);
    const toolRun = calls[1];
    assert.deepEqual(toolRun, {
      connectionId: "g1",
      skill: "email.list",
      payload: { sender: "a@b.c" },
      idempotencyKey: "run1abcd-agent-1-1-0",
    });
    const second = calls[2].payload.messages;
    assert.deepEqual(second.map((m) => m.role), ["user", "assistant", "tool"]);
    assert.equal(second[2].toolCallId, "c1");
    assert.deepEqual(JSON.parse(second[2].content).asked, { sender: "a@b.c" });
  });

  it("describes each tool to the model from the catalog fields", async () => {
    const { definitions, tools } = await buildTools(
      [
        { connectionId: "g1", skill: "email.send" },
        { connectionId: "g2", skill: "email.send" },
      ],
      describeAction,
      ["category"],
    );
    assert.deepEqual(definitions.map((d) => d.name), ["gmail_email_send", "gmail_email_send_2", "final_answer"]);
    assert.match(definitions[0].description, /me@example.com/);
    assert.match(definitions[0].description, /changes data/);
    assert.deepEqual(definitions[0].parameters.properties.to, { type: "array", items: { type: "string" } });
    assert.deepEqual(definitions[0].parameters.required, ["to", "subject", "text"]);
    assert.deepEqual(definitions[2].parameters.required, ["category"]);
    assert.equal(tools[1].connectionId, "g2");
  });

  it("gives a failed tool's error back to the model instead of failing", async () => {
    const { calls, ctx } = harness(
      [
        { tool_calls: [{ id: "c1", name: "gmail_email_send", input: { to: ["x"] } }] },
        { text: "Could not send" },
      ],
      {
        "email.send": () => {
          throw Object.assign(new Error("Missing: subject"), { code: "INVALID_INPUT" });
        },
      },
    );
    const out = await runAgent({ ...BASE, tools: [{ connectionId: "g1", skill: "email.send" }] }, ctx);
    assert.equal(out.toolCalls[0].ok, false);
    assert.equal(out.toolCalls[0].error.code, "INVALID_INPUT");
    const result = calls.at(-1).payload.messages.at(-1);
    assert.equal(result.isError, true);
    assert.match(result.content, /Missing: subject/);
  });

  it("refuses a tool it was not given", async () => {
    const { calls, ctx } = harness([
      { tool_calls: [{ id: "c1", name: "slack_message_send", input: {} }] },
      { text: "ok" },
    ]);
    await runAgent(BASE, ctx);
    assert.equal(calls.filter((c) => c.skill !== "chat.complete").length, 0);
    assert.match(calls.at(-1).payload.messages.at(-1).content, /no tool called/);
  });

  it("fills the answer fields from final_answer, for later steps", async () => {
    const { calls, ctx } = harness([
      { tool_calls: [{ id: "f", name: "final_answer", input: { category: "pricing", urgent: true } }] },
    ]);
    const out = await runAgent({ ...BASE, outputFields: ["category", "urgent"] }, ctx);
    assert.equal(out.category, "pricing");
    assert.equal(out.urgent, "true");
    assert.match(calls[0].payload.system, /call final_answer with: category, urgent/);
  });

  it("takes the answer fields from JSON text, and fails when they are missing", async () => {
    const ok = harness([{ text: 'Here: {"category": "support"}' }]);
    assert.equal((await runAgent({ ...BASE, outputFields: ["category"] }, ok.ctx)).category, "support");
    const missing = harness([{ text: "I think it is support" }]);
    await assert.rejects(runAgent({ ...BASE, outputFields: ["category"] }, missing.ctx), { code: "AGENT_NO_ANSWER" });
  });

  it("stops after the most turns", async () => {
    const loop = { tool_calls: [{ id: "c", name: "gmail_email_list", input: {} }] };
    const { ctx } = harness([loop, loop], { "email.list": () => ({ items: [] }) });
    await assert.rejects(
      runAgent({ ...BASE, maxTurns: 2, tools: [{ connectionId: "g1", skill: "email.list" }] }, ctx),
      { code: "AGENT_TURN_LIMIT" },
    );
  });

  it("refuses a tool that is not allowed before calling the model", async () => {
    const { calls, ctx } = harness([{ text: "x" }]);
    await assert.rejects(runAgent({ ...BASE, tools: [{ connectionId: "g1", skill: "drive.delete" }] }, ctx));
    assert.equal(calls.length, 0);
  });

  it("runs inside a flow, with references resolved and its answer usable later", async () => {
    const steps = [];
    const { ctx } = harness([{ tool_calls: [{ id: "f", name: "final_answer", input: { category: "pricing" } }] }]);
    const out = await runFlow({
      flow: {
        nodes: [
          { id: "trigger", type: "trigger", config: { source: "manual" } },
          { id: "agent-1", type: "agent", config: { ...BASE, prompt: "Classify: {{trigger.subject}}", outputFields: ["category"] } },
          { id: "end-1", type: "end", config: { result: "It is {{agent-1.category}}" } },
        ],
        edges: [
          { from: "trigger", to: "agent-1" },
          { from: "agent-1", to: "end-1" },
        ],
      },
      runId: "run1abcd",
      triggerData: { subject: "Price?" },
      runAction: ctx.runAction,
      describeAction,
      saveStep: async (s) => steps.push(s),
    });
    assert.equal(out.status, "done");
    assert.equal(out.result, "It is pricing");
    assert.equal(steps[1].input.prompt, "Classify: Price?");
  });
});

describe("AI agent validation", () => {
  function flowWith(config) {
    return {
      nodes: [
        { id: "trigger", type: "trigger", config: { source: "manual" } },
        { id: "agent-1", type: "agent", config },
      ],
      edges: [{ from: "trigger", to: "agent-1" }],
    };
  }

  it("accepts a complete agent", () => {
    const config = { ...BASE, tools: [{ connectionId: "g1", skill: "email.send" }], outputFields: ["category"], maxTurns: 4 };
    assert.deepEqual(validateFlow(flowWith(config), { forRun: true }), []);
  });

  it("asks for the account, model and task before a run, not while building", () => {
    assert.deepEqual(validateFlow(flowWith({})), []);
    assert.deepEqual(validateFlow(flowWith({}), { forRun: true }), [
      'AI agent "agent-1": choose an account',
      'AI agent "agent-1": choose a model',
      'AI agent "agent-1": write the task',
    ]);
  });

  it("checks tools, answer fields, turns and temperature", () => {
    const problems = validateFlow(
      flowWith({
        tools: [{ connectionId: "g1" }, { connectionId: "g1", skill: "x" }, { connectionId: "g1", skill: "x" }],
        outputFields: ["text", "1bad", "ok", "ok"],
        maxTurns: 50,
        temperature: 3,
        model: "{{trigger.model}}",
      }),
    );
    assert.deepEqual(problems, [
      'AI agent "agent-1": the account and model must be chosen, not a reference',
      'AI agent "agent-1": each tool needs an account and an operation',
      'AI agent "agent-1": the tool "x" is listed twice',
      'AI agent "agent-1": "text" is already part of the agent\'s output; pick another name',
      'AI agent "agent-1": answer field "1bad" must start with a letter and use letters, digits or _',
      'AI agent "agent-1": answer field "ok" is listed twice',
      'AI agent "agent-1": turns must be a whole number from 1 to 10',
      'AI agent "agent-1": temperature must be between 0 and 2',
    ]);
  });
});
