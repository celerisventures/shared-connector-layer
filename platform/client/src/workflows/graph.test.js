import { describe, expect, it } from "vitest";
import {
  autoLayout,
  looksCramped,
  fromRf,
  highlightRun,
  newActionNode,
  newAgentNode,
  inputSources,
  valueAt,
  newNode,
  newTriggerNode,
  flowProblems,
  nodeSummary,
  referenceOptions,
  toRf,
  visitedEdges,
} from "./graph.js";

// What `GET /api/node-types` returns, shortened: the service describes both
// the trigger's event and each action's result, so nothing is listed here.
const CATALOG = {
  triggers: [
    {
      source: "email",
      type: "EmailMessage",
      fields: ["id", "thread_id", "sender", "to", "subject", "text"],
    },
  ],
  actions: {
    gmail: {
      "email.reply": { output: { type: "object", ref: "SendResult" } },
    },
  },
  types: {
    SendResult: {
      fields: {
        message_id: { type: "text" },
        thread_id: { type: "text" },
        sent_at: { type: "datetime" },
      },
    },
  },
};

const TRIGGER_FIELDS = CATALOG.triggers[0].fields;
const connectorOf = () => "gmail";

function flow() {
  return {
    id: "f1",
    name: "Triage",
    nodes: [
      { id: "trigger", type: "trigger", name: "New email", config: { source: "email" }, position: { x: 0, y: 0 } },
      {
        id: "cond-price",
        type: "condition",
        name: "Price?",
        config: { field: "{{trigger.subject}}", operator: "contains", value: "price" },
        position: { x: 200, y: 0 },
      },
      {
        id: "reply-price",
        type: "action",
        name: "Reply",
        config: { connectionId: "c1", skill: "email.reply", fields: { text: "hi" } },
        position: { x: 400, y: 0 },
      },
      { id: "end-price", type: "end", name: "Done", config: { result: "ok" }, position: { x: 600, y: 0 } },
      { id: "end-other", type: "end", name: "Other", config: { result: "no" }, position: { x: 400, y: 150 } },
    ],
    edges: [
      { from: "trigger", to: "cond-price" },
      { from: "cond-price", branch: "true", to: "reply-price" },
      { from: "cond-price", branch: "false", to: "end-other" },
      { from: "reply-price", to: "end-price" },
    ],
  };
}

describe("graph helpers", () => {
  it("newNode picks the first free numbered id", () => {
    expect(newNode("action", [], { x: 1, y: 2 }).id).toBe("action-1");
    expect(newNode("action", ["action-1"], { x: 0, y: 0 }).id).toBe("action-2");
    expect(newNode("action", ["action-2"], { x: 0, y: 0 }).id).toBe("action-1");
  });

  it("newNode gives each type its default config", () => {
    expect(newNode("trigger", [], { x: 0, y: 0 }).id).toBe("trigger");
    expect(newNode("condition", [], { x: 0, y: 0 }).config).toEqual({
      field: "{{trigger.subject}} {{trigger.text}}",
      operator: "contains",
      value: "",
    });
    expect(newNode("action", [], { x: 0, y: 0 }).config).toEqual({
      connectionId: "",
      skill: "",
      fields: {},
    });
    expect(newNode("end", [], { x: 5, y: 6 }).position).toEqual({ x: 5, y: 6 });
  });

  it("toRf then fromRf returns the same nodes and edges", () => {
    const original = flow();
    const back = fromRf(toRf(original), original);
    expect(back.nodes).toEqual(original.nodes);
    expect(back.edges).toEqual(original.edges);
    expect(back.name).toBe("Triage");
  });

  it("a condition edge uses its branch as the source handle", () => {
    const rf = toRf(flow());
    const yes = rf.edges.find((e) => e.target === "reply-price");
    expect(yes.sourceHandle).toBe("true");
    const plain = rf.edges.find((e) => e.target === "cond-price");
    expect(plain.sourceHandle ?? null).toBeNull();
  });

  it("every step can be deleted, the trigger too (to pick another)", () => {
    const rf = toRf(flow());
    expect(rf.nodes.find((n) => n.id === "trigger").deletable).toBe(true);
    expect(rf.nodes.find((n) => n.id === "end-price").deletable).not.toBe(false);
  });

  it("referenceOptions lists upstream nodes only", () => {
    const refs = referenceOptions(flow(), "reply-price", CATALOG, connectorOf);
    expect(refs).toContain("{{trigger.subject}}");
    for (const f of TRIGGER_FIELDS) expect(refs).toContain(`{{trigger.${f}}}`);
    expect(refs).toContain("{{cond-price.matched}}");
    expect(refs).not.toContain("{{end-price.result}}");
    expect(refs.some((r) => r.includes("reply-price"))).toBe(false);
  });

  it("referenceOptions offers an email action's real output fields", () => {
    const refs = referenceOptions(flow(), "end-price", CATALOG, connectorOf);
    expect(refs).toContain("{{reply-price.message_id}}");
    expect(refs).toContain("{{reply-price.thread_id}}");
    expect(refs).not.toContain("{{reply-price.id}}");
  });

  it("referenceOptions offers nothing for an action whose skill is not chosen", () => {
    const f = flow();
    f.nodes.find((n) => n.id === "reply-price").config.skill = "";
    const refs = referenceOptions(f, "end-price", CATALOG, connectorOf);
    expect(refs.some((r) => r.includes("reply-price"))).toBe(false);
  });

  it("referenceOptions offers nothing without a catalog", () => {
    expect(referenceOptions(flow(), "reply-price")).toEqual([
      "{{cond-price.matched}}",
    ]);
  });

  it("highlightRun marks visited ids and the failed id", () => {
    const steps = [
      { nodeId: "trigger", error: null },
      { nodeId: "cond-price", error: null },
      { nodeId: "reply-price", error: { code: "NOT_FOUND", message: "x" } },
    ];
    const { visitedIds, failedId } = highlightRun(steps);
    expect([...visitedIds]).toEqual(["trigger", "cond-price", "reply-price"]);
    expect(failedId).toBe("reply-price");
    expect(highlightRun([]).failedId).toBeNull();
  });
});

describe("editor helpers", () => {
  const flow = {
    nodes: [
      { id: "trigger", type: "trigger", config: { source: "email" } },
      { id: "c", type: "condition", config: { field: "{{trigger.subject}} {{trigger.text}}", operator: "contains", value: "price" } },
      { id: "a", type: "action", config: { connectionId: "", skill: "", fields: {} } },
      { id: "e", type: "end", config: { result: "Done" } },
      { id: "lonely", type: "end", config: { result: "" } },
    ],
    edges: [
      { from: "trigger", to: "c" },
      { from: "c", branch: "true", to: "a" },
      { from: "c", branch: "false", to: "e" },
    ],
  };

  it("visitedEdges pairs consecutive steps", () => {
    const keys = visitedEdges([{ nodeId: "trigger" }, { nodeId: "c" }, { nodeId: "a" }]);
    expect([...keys]).toEqual(["trigger->c", "c->a"]);
  });

  it("nodeSummary says what each box does", () => {
    expect(nodeSummary(flow.nodes[0])).toBe("When a new email arrives");
    expect(nodeSummary(flow.nodes[1])).toBe("Subject or body contains “price”");
    expect(nodeSummary(flow.nodes[2])).toBe("Choose an action");
    expect(
      nodeSummary(
        { type: "action", config: { connectionId: "x", skill: "email.reply" } },
        [{ id: "x", connector: "gmail", accountLabel: "me@example.com" }],
      ),
    ).toBe("email.reply · me@example.com");
    expect(nodeSummary(flow.nodes[4])).toBe("Finish");
  });

  it("flowProblems lists what still needs doing, per node", () => {
    const problems = flowProblems(flow, { connections: [] });
    const byNode = (id) => problems.filter((p) => p.nodeId === id).map((p) => p.message);
    expect(byNode("a")).toEqual(["Connect this to a next step", "Choose an action"]);
    expect(byNode("lonely")).toEqual(["Not connected: nothing leads to this step"]);
    expect(byNode("c")).toEqual([]);
    expect(byNode("trigger")).toEqual([]);
  });

  it("flowProblems asks for required action fields", () => {
    const f = {
      nodes: [
        { id: "trigger", type: "trigger", config: {} },
        { id: "a", type: "action", config: { connectionId: "x", skill: "email.reply", fields: { messageId: "1" } } },
      ],
      edges: [{ from: "trigger", to: "a" }, { from: "a", to: "a2" }],
    };
    const problems = flowProblems(f, {
      connections: [{ id: "x", connector: "gmail" }],
      actions: { gmail: { "email.reply": { fields: [{ name: "messageId", required: true }, { name: "text", required: true }] } } },
    });
    expect(problems.map((p) => p.message)).toEqual(["Fill in text"]);
  });
});

describe("autoLayout", () => {
  it("puts each step a column right of its parent, yes above no, parent centred", () => {
    const flow = {
      nodes: [
        { id: "trigger", type: "trigger" },
        { id: "c", type: "condition" },
        { id: "yes", type: "action" },
        { id: "no", type: "end" },
        { id: "done", type: "end" },
      ],
      edges: [
        { from: "trigger", to: "c" },
        { from: "c", branch: "false", to: "no" },
        { from: "c", branch: "true", to: "yes" },
        { from: "yes", to: "done" },
      ],
    };
    const pos = autoLayout(flow, { colWidth: 100, rowHeight: 10 });
    expect(pos.trigger.x).toBe(0);
    expect(pos.c.x).toBe(100);
    expect(pos.yes).toEqual({ x: 200, y: 0 });
    expect(pos.done).toEqual({ x: 300, y: 0 });
    expect(pos.no).toEqual({ x: 200, y: 10 });
    expect(pos.c.y).toBe(5);
    expect(pos.trigger.y).toBe(5);
  });

  it("places every node, including unconnected ones", () => {
    const flow = {
      nodes: [{ id: "trigger", type: "trigger" }, { id: "loose", type: "end" }],
      edges: [],
    };
    const pos = autoLayout(flow);
    expect(Object.keys(pos).sort()).toEqual(["loose", "trigger"]);
    expect(pos.loose.y).toBeGreaterThan(pos.trigger.y);
  });

  it("looksCramped spots overlapping boxes", () => {
    expect(looksCramped([{ position: { x: 0, y: 0 } }, { position: { x: 210, y: 0 } }])).toBe(true);
    expect(looksCramped([{ position: { x: 0, y: 0 } }, { position: { x: 300, y: 0 } }])).toBe(false);
  });
});

describe("nodes made from blocks", () => {
  it("newNode takes the block's name, key prefix and presets, and keeps the block through toRf/fromRf", () => {
    const block = {
      key: "post-slack",
      executor: "action",
      label: "Post to Slack",
      skill: "message.send",
      fields: [{ name: "text", default: "hi" }],
    };
    const node = newNode("action", ["post-slack-1"], { x: 1, y: 2 }, block);
    expect(node).toMatchObject({
      id: "post-slack-2",
      type: "action",
      block: "post-slack",
      name: "Post to Slack",
      config: { connectionId: "", skill: "message.send", fields: { text: "hi" } },
    });
    const round = fromRf(toRf({ nodes: [node], edges: [] }));
    expect(round.nodes[0].block).toBe("post-slack");
  });

  it("a built-in block keyed by its type adds no block field", () => {
    const node = newNode("end", [], null, { key: "end", executor: "end", label: "End", fields: [] });
    expect(node.id).toBe("end-1");
    expect(node.block).toBeUndefined();
  });
});

describe("newActionNode", () => {
  const gmail = { id: "gmail", label: "Gmail" };
  const reply = {
    skill: "email.reply",
    label: "Reply to an email",
    fields: [{ name: "messageId", default: "{{trigger.id}}", hidden: true }, { name: "text", default: null }],
  };

  it("names the step after the operation, numbers it after the app, presets fields", () => {
    const node = newActionNode(gmail, reply, ["gmail-1"], { x: 5, y: 6 });
    expect(node).toEqual({
      id: "gmail-2",
      type: "action",
      provider: "gmail",
      name: "Reply to an email",
      config: { connectionId: "", skill: "email.reply", fields: { messageId: "{{trigger.id}}" } },
      position: { x: 5, y: 6 },
    });
    expect(fromRf(toRf({ nodes: [node], edges: [] })).nodes[0].provider).toBe("gmail");
  });

  it("without an operation, the step is the app alone, named after it", () => {
    const node = newActionNode(gmail, null, [], { x: 0, y: 0 });
    expect(node.name).toBe("Gmail");
    expect(node.config).toEqual({ connectionId: "", skill: "", fields: {} });
  });

  it("chooses the account when there is exactly one for the app", () => {
    const one = newActionNode(gmail, reply, [], null, [
      { id: "c1", connector: "gmail" },
      { id: "c2", connector: "slack" },
    ]);
    expect(one.config.connectionId).toBe("c1");
    const two = newActionNode(gmail, reply, [], null, [
      { id: "c1", connector: "gmail" },
      { id: "c3", connector: "gmail" },
    ]);
    expect(two.config.connectionId).toBe("");
  });
});

describe("triggers", () => {
  it("newTriggerNode makes the one trigger, remembering its app", () => {
    expect(newTriggerNode("email", { id: "gmail" }, { x: 1, y: 2 })).toEqual({
      id: "trigger",
      type: "trigger",
      provider: "gmail",
      name: "New email",
      config: { source: "email" },
      position: { x: 1, y: 2 },
    });
    const manual = newTriggerNode("manual", null);
    expect(manual.name).toBe("Run manually");
    expect(manual.provider).toBeUndefined();
    expect(nodeSummary(manual)).toBe("When you click Run");
  });

  it("an empty flow's only problem is the missing trigger", () => {
    expect(flowProblems({ nodes: [], edges: [] })).toEqual([
      { nodeId: null, message: "Add a trigger to start the workflow" },
    ]);
  });
});

describe("references to an app step", () => {
  it("are offered from its app before an account is chosen", () => {
    const flow = {
      nodes: [
        { id: "trigger", type: "trigger", config: { source: "manual" } },
        { id: "gmail-1", type: "action", provider: "gmail", config: { connectionId: "", skill: "email.reply" } },
        { id: "end-1", type: "end", config: {} },
      ],
      edges: [
        { from: "trigger", to: "gmail-1" },
        { from: "gmail-1", to: "end-1" },
      ],
    };
    const refs = referenceOptions(flow, "end-1", CATALOG, () => null);
    expect(refs.some((r) => r.startsWith("{{gmail-1."))).toBe(true);
  });
});

describe("AI agent steps", () => {
  const block = { key: "agent", executor: "agent", label: "AI agent", fields: [{ name: "outputFields", default: "category, reply" }] };
  const conns = [
    { id: "a1", connector: "anthropic", accountLabel: "Anthropic key …1" },
    { id: "o1", connector: "openai", accountLabel: "OpenAI key …2" },
    { id: "g1", connector: "gmail", accountLabel: "me@x" },
  ];

  it("a new agent takes the block's defaults and the provider's only account", () => {
    const node = newAgentNode({ id: "anthropic", label: "Anthropic" }, block, ["trigger"], { x: 1, y: 2 }, conns, ["anthropic", "openai"]);
    expect(node).toMatchObject({ id: "agent-1", type: "agent", provider: "anthropic", name: "Anthropic agent" });
    expect(node.config).toMatchObject({ connectionId: "a1", model: "", tools: [], outputFields: ["category", "reply"] });
    // Under a manual trigger, a task that reads the email is left out.
    const emailTask = { ...block, fields: [{ name: "prompt", default: "Reply to {{trigger.text}}" }] };
    expect(newAgentNode(null, emailTask, [], {}, [], [], { emailTrigger: false }).config.prompt).toBe("");
    expect(newAgentNode(null, emailTask, [], {}, [], []).config.prompt).toBe("Reply to {{trigger.text}}");
    // A preset with no provider: two model accounts fit, so none is chosen.
    expect(newAgentNode(null, block, [], {}, conns, ["anthropic", "openai"]).config.connectionId).toBe("");
  });

  it("offers its answer fields and text to later steps", () => {
    const flow = {
      nodes: [
        { id: "trigger", type: "trigger", config: { source: "manual" } },
        { id: "agent-1", type: "agent", config: { outputFields: ["category"] } },
        { id: "end-1", type: "end", config: {} },
      ],
      edges: [
        { from: "trigger", to: "agent-1" },
        { from: "agent-1", to: "end-1" },
      ],
    };
    expect(referenceOptions(flow, "end-1", { triggers: [] })).toEqual(["{{agent-1.category}}", "{{agent-1.text}}"]);
  });

  it("summarises the model and tools, and lists what is missing", () => {
    expect(nodeSummary({ type: "agent", config: {} })).toBe("Choose a model");
    expect(nodeSummary({ type: "agent", config: { model: "m", tools: [{}, {}] } })).toBe("m · 2 tools");
    const flow = {
      nodes: [
        { id: "trigger", type: "trigger", config: { source: "manual" } },
        { id: "agent-1", type: "agent", config: { tools: [{ connectionId: "gone", skill: "email.send" }] } },
      ],
      edges: [{ from: "trigger", to: "agent-1" }],
    };
    expect(flowProblems(flow, { connections: conns }).map((p) => p.message)).toEqual([
      "Connect this to a next step",
      "Choose a model account",
      "Choose a model",
      "Write the task",
      "A tool's account is no longer connected",
    ]);
  });
});

describe("input panel sources", () => {
  const catalog = {
    triggers: [{ source: "email", type: "EmailMessage", fields: ["id", "subject"] }],
    actions: { gmail: { "email.list": { output: { type: "object", ref: "EmailPage" } } } },
    types: {
      EmailPage: { fields: { items: { type: "list", of: { type: "object", ref: "EmailMessage" } }, next_page_token: { type: "text" } } },
      EmailMessage: { fields: { id: { type: "text" }, subject: { type: "text" } } },
    },
  };
  const flow = {
    nodes: [
      { id: "trigger", type: "trigger", name: "New email", config: { source: "email" } },
      { id: "gmail-1", type: "action", provider: "gmail", name: "Search emails", config: { skill: "email.list" } },
      { id: "agent-1", type: "agent", name: "Agent", config: {} },
    ],
    edges: [
      { from: "trigger", to: "gmail-1" },
      { from: "gmail-1", to: "agent-1" },
    ],
  };

  it("lists earlier steps nearest first, with their fields as a tree and last-run values", () => {
    const steps = [{ nodeId: "gmail-1", output: { items: [{ id: "m1", subject: "Hello" }] } }];
    const sources = inputSources(flow, "agent-1", catalog, () => null, steps);
    expect(sources.map((s) => s.nodeId)).toEqual(["gmail-1", "trigger"]);
    const items = sources[0].fields.find((f) => f.key === "items");
    expect(items.children[0].path).toBe("items.0");
    expect(items.children[0].children.map((c) => c.path)).toEqual(["items.0.id", "items.0.subject"]);
    expect(valueAt(sources[0].output, "items.0.subject")).toBe("Hello");
    expect(sources[1].fields.map((f) => f.path)).toEqual(["id", "subject"]);
    expect(sources[1].output).toBeNull();
  });
});
