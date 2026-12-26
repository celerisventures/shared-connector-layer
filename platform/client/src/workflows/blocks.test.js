import { describe, expect, it } from "vitest";
import {
  agentPresets,
  blockNotice,
  blockOf,
  configFromBlock,
  groupOperations,
  lookOf,
  paletteBlocks,
  pickerModels,
  pickerProviders,
  pickerProviders,
  providerIdOf,
} from "./blocks.js";

const BLOCKS = [
  { key: "trigger", executor: "trigger", label: "New email", icon: "mail", color: "blue", order: 0, enabled: true, fields: [] },
  { key: "end", executor: "end", label: "Finish", icon: "flag", color: "rose", order: 90, enabled: true, fields: [{ name: "result", default: "ok" }] },
  { key: "post-slack", executor: "action", label: "Post to Slack", icon: "chat", color: "teal", order: 40, enabled: true, connector: "slack", skill: "message.send", fields: [{ name: "target", default: "#x", hidden: true }] },
  { key: "old", executor: "action", label: "Old", icon: "bolt", color: "gray", order: 5, enabled: false, fields: [] },
];

describe("blocks", () => {
  it("finds a node's block by its key, else by its type", () => {
    expect(blockOf({ type: "action", block: "post-slack" }, BLOCKS).label).toBe("Post to Slack");
    expect(blockOf({ type: "end" }, BLOCKS).label).toBe("Finish");
    expect(blockOf({ type: "condition" }, BLOCKS)).toBeNull();
  });

  it("reads React Flow nodes by their flow type, not React Flow's own type", () => {
    const rf = { type: "flowNode", data: { flowType: "end" } };
    expect(blockOf(rf, BLOCKS).label).toBe("Finish");
    expect(lookOf({ type: "flowNode", data: { flowType: "condition" } }, BLOCKS).label).toBe("Condition");
    expect(blockOf({ type: "flowNode", data: { flowType: "action", block: "post-slack" } }, BLOCKS).key).toBe("post-slack");
  });

  it("looks fall back per type when there is no block", () => {
    const look = lookOf({ type: "condition" }, BLOCKS);
    expect(look.label).toBe("Condition");
    expect(look.color.main).toBe("#8b5cf6");
    expect(lookOf({ type: "end" }, BLOCKS).color.main).toBe("#f43f5e");
  });

  it("the picker's logic steps leave out the trigger, action blocks and disabled ones", () => {
    expect(paletteBlocks(BLOCKS).map((b) => b.key)).toEqual(["end"]);
  });

  it("a new node's config takes the block's presets", () => {
    const action = configFromBlock(BLOCKS[2], { connectionId: "", skill: "", fields: {} });
    expect(action).toEqual({ connectionId: "", skill: "message.send", fields: { target: "#x" } });
    expect(configFromBlock(BLOCKS[1], { result: "" })).toEqual({ result: "ok" });
  });

  it("warns, without failing, when a node's block is gone or switched off", () => {
    expect(blockNotice({ block: "gone" }, BLOCKS)).toMatch(/removed/);
    expect(blockNotice({ block: "old" }, BLOCKS)).toMatch(/switched off/);
    expect(blockNotice({ block: "post-slack" }, BLOCKS)).toBeNull();
    expect(blockNotice({}, BLOCKS)).toBeNull();
  });
});

const PROVIDERS = [
  {
    id: "gmail",
    label: "Gmail",
    color: "rose",
    enabled: true,
    operations: [
      { skill: "email.send", label: "Send an email", group: "Email", enabled: true },
      { skill: "email.reply", label: "Reply to an email", group: "Email", enabled: true },
      { skill: "label.add", label: "Add a label", group: "Label", enabled: false },
    ],
  },
  { id: "slack", label: "Slack", color: "violet", enabled: false, operations: [{ skill: "message.send", group: "Message", enabled: true }] },
  { id: "jira", label: "Jira", color: "blue", enabled: true, operations: [{ skill: "issue.get", group: "Issue", enabled: false }] },
];

describe("apps", () => {
  it("an action step finds its app by its own provider, else by its account", () => {
    expect(providerIdOf({ type: "action", provider: "gmail" })).toBe("gmail");
    expect(providerIdOf({ data: { flowType: "action", config: { connectionId: "c1" } } }, [{ id: "c1", connector: "outlook" }])).toBe("outlook");
    expect(providerIdOf({ type: "action", config: {} })).toBeNull();
  });

  it("an action step looks like its app, with its logo", () => {
    const look = lookOf({ type: "action", provider: "gmail" }, BLOCKS, { providers: PROVIDERS });
    expect(look.label).toBe("Gmail");
    expect(look.logo).toBe("gmail");
    expect(look.color.main).toBe("#f43f5e");
    // No app yet: falls back to the plain action look.
    expect(lookOf({ type: "action", config: {} }, BLOCKS).label).toBe("Action");
  });

  it("the picker offers enabled apps with at least one enabled operation", () => {
    const apps = pickerProviders(PROVIDERS);
    expect(apps.map((p) => p.id)).toEqual(["gmail"]);
    expect(apps[0].operations.map((o) => o.skill)).toEqual(["email.send", "email.reply"]);
  });

  it("groups operations by what they act on", () => {
    expect(groupOperations(PROVIDERS[0].operations).map((g) => [g.group, g.operations.length])).toEqual([
      ["Email", 2],
      ["Label", 1],
    ]);
  });
});

describe("AI in the picker", () => {
  const providers = [
    { id: "gmail", kind: "email", label: "Gmail", enabled: true, operations: [{ skill: "email.send", enabled: true }] },
    { id: "anthropic", kind: "llm", label: "Anthropic", enabled: true, operations: [{ skill: "chat.complete", enabled: true }] },
    { id: "openai", kind: "llm", label: "OpenAI", enabled: false, operations: [{ skill: "chat.complete", enabled: true }] },
  ];

  it("offers models under AI and keeps them out of the apps", () => {
    expect(pickerModels(providers).map((p) => p.id)).toEqual(["anthropic"]);
    expect(pickerProviders(providers).map((p) => p.id)).toEqual(["gmail"]);
  });

  it("agent blocks are AI presets, not logic steps", () => {
    const blocks = [
      { key: "agent", executor: "agent", label: "AI agent", enabled: true },
      { key: "classify", executor: "agent", label: "Classify", enabled: true },
      { key: "condition", executor: "condition", label: "Condition", enabled: true },
    ];
    expect(paletteBlocks(blocks).map((b) => b.key)).toEqual(["condition"]);
    expect(agentPresets(blocks).map((b) => b.key)).toEqual(["classify"]);
  });

  it("an agent looks like its block, with its provider's logo", () => {
    const look = lookOf(
      { type: "agent", provider: "anthropic", config: {} },
      [{ key: "agent", executor: "agent", label: "AI agent", icon: "sparkle", color: "indigo" }],
      { providers },
    );
    expect(look).toMatchObject({ label: "AI agent", logo: "anthropic" });
    expect(look.provider.label).toBe("Anthropic");
  });
});
