import { describe, expect, it } from "vitest";
import {
  fromRf,
  highlightRun,
  newNode,
  referenceOptions,
  toRf,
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

  it("the trigger cannot be deleted from the canvas", () => {
    const rf = toRf(flow());
    expect(rf.nodes.find((n) => n.id === "trigger").deletable).toBe(false);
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
