/**
 * Blocks come from the database (`GET /api/node-types` → `blocks`). These
 * helpers turn one into what the canvas and the forms need.
 */
import { ICONS_BY_NAME, NODE_ICONS } from "./icons.jsx";
import { toolMeta } from "../tools/meta.js";

/** Block colour name → strong and soft shade. Same names as the server. */
export const BLOCK_COLORS = {
  blue: { main: "#3b82f6", ink: "#2563eb", soft: "#eff6ff" },
  violet: { main: "#8b5cf6", ink: "#7c3aed", soft: "#f5f3ff" },
  green: { main: "#10b981", ink: "#059669", soft: "#ecfdf5" },
  gray: { main: "#9ca3af", ink: "#4b5563", soft: "#f3f4f6" },
  amber: { main: "#f59e0b", ink: "#d97706", soft: "#fffbeb" },
  rose: { main: "#f43f5e", ink: "#e11d48", soft: "#fff1f2" },
  teal: { main: "#14b8a6", ink: "#0d9488", soft: "#f0fdfa" },
  indigo: { main: "#6366f1", ink: "#4f46e5", soft: "#eef2ff" },
};

const FALLBACK = {
  trigger: { label: "Trigger", icon: "mail", color: "blue" },
  condition: { label: "Condition", icon: "branch", color: "violet" },
  action: { label: "Action", icon: "send", color: "green" },
  agent: { label: "AI agent", icon: "sparkle", color: "indigo" },
  end: { label: "End", icon: "flag", color: "gray" },
};

/**
 * The block a node was made from: its own `block`, else the built-in block of
 * its type (the built-ins are keyed by type, so older flows resolve too).
 */
/** A flow node, or a React Flow node (whose own `type` is "flowNode"). */
function typeAndKey(node) {
  if (node?.data?.flowType) {
    return { type: node.data.flowType, key: node.data.block ?? node.data.flowType };
  }
  return { type: node?.type, key: node?.block ?? node?.type };
}

export function blockOf(node, blocks = []) {
  const { key } = typeAndKey(node);
  return blocks.find((b) => b.key === key) ?? null;
}

/**
 * The app an action step belongs to: its own `provider`, else the connector of
 * the account it uses (older steps), else none yet.
 */
export function providerIdOf(node, connections = []) {
  const data = node?.data ?? node;
  if (data?.provider) return data.provider;
  if ((data?.flowType ?? data?.type) === "trigger") return null;
  const connectionId = data?.config?.connectionId;
  return connections.find((c) => c.id === connectionId)?.connector ?? null;
}

export function providerOf(node, providers = [], connections = []) {
  const id = providerIdOf(node, connections);
  if (!id) return null;
  return providers.find((p) => p.id === id) ?? { id, label: toolMeta(id).name, color: "gray", operations: [] };
}

export function operationOf(provider, skill) {
  return provider?.operations?.find((o) => o.skill === skill) ?? null;
}

/**
 * Label, icon and colours for a node. An action step looks like its app
 * (with the app's logo in `logo`); other steps like their block, with a
 * fallback per type.
 */
export function lookOf(node, blocks = [], { providers = [], connections = [] } = {}) {
  const { type } = typeAndKey(node);
  const data = node?.data ?? node;
  // A trigger from an app looks like that app; a manual one has its own look.
  if (type === "trigger" && data?.config?.source === "manual") {
    return {
      label: "Manual trigger",
      description: "Starts when you click Run.",
      Icon: ICONS_BY_NAME.bolt,
      color: BLOCK_COLORS.blue,
      block: null,
    };
  }
  if (type === "trigger" && data?.provider) {
    const provider = providers.find((p) => p.id === data.provider);
    return {
      label: `${provider?.label ?? toolMeta(data.provider).name} trigger`,
      description: "Starts when a new email arrives.",
      Icon: NODE_ICONS.trigger,
      logo: data.provider,
      color: BLOCK_COLORS[provider?.color] ?? BLOCK_COLORS.blue,
      block: null,
    };
  }
  if (type === "action") {
    const provider = providerOf(node, providers, connections);
    if (provider) {
      return {
        label: provider.label,
        description: provider.description ?? "",
        Icon: NODE_ICONS.action,
        logo: provider.id,
        color: BLOCK_COLORS[provider.color] ?? BLOCK_COLORS.gray,
        block: null,
        provider,
      };
    }
  }
  if (type === "agent") {
    // An AI step looks like its block, with the model provider's logo once known.
    const block = blockOf(node, blocks) ?? blocks.find((b) => b.key === "agent") ?? null;
    const providerId = providerIdOf(node, connections);
    const provider = providerId ? providers.find((p) => p.id === providerId) : null;
    return {
      label: block?.label ?? FALLBACK.agent.label,
      description: block?.description ?? "",
      Icon: ICONS_BY_NAME[block?.icon] ?? ICONS_BY_NAME.sparkle,
      ...(providerId ? { logo: providerId } : {}),
      color: BLOCK_COLORS[block?.color] ?? BLOCK_COLORS.indigo,
      block,
      provider,
    };
  }
  const block = blockOf(node, blocks);
  const base = FALLBACK[type] ?? FALLBACK.action;
  const color = BLOCK_COLORS[block?.color] ?? BLOCK_COLORS[base.color];
  return {
    label: block?.label ?? base.label,
    description: block?.description ?? "",
    Icon: ICONS_BY_NAME[block?.icon] ?? NODE_ICONS[type] ?? ICONS_BY_NAME.bolt,
    color,
    block,
  };
}

/** A warning when a node's block was removed or switched off. Not an error: it still runs. */
export function blockNotice(node, blocks = []) {
  const key = node?.block;
  if (!key || !blocks.length) return null;
  const block = blocks.find((b) => b.key === key);
  if (!block) return `The “${key}” block was removed. This step still runs as before.`;
  if (!block.enabled) return `The “${block.label}” block is switched off. This step still runs as before.`;
  return null;
}

function byOrder(a, b) {
  return (a.order ?? 100) - (b.order ?? 100) || a.label.localeCompare(b.label);
}

/**
 * The picker's logic steps: enabled blocks except the trigger, AI steps
 * (offered under AI) and any old action blocks.
 */
export function paletteBlocks(blocks = []) {
  return blocks
    .filter((b) => b.enabled !== false && !["trigger", "action", "agent"].includes(b.executor))
    .sort(byOrder);
}

/** AI presets an admin made (agent blocks other than the built-in one). */
export function agentPresets(blocks = []) {
  return blocks.filter((b) => b.enabled !== false && b.executor === "agent" && b.key !== "agent").sort(byOrder);
}

/** Language model providers to offer under AI: enabled ones. */
export function pickerModels(providers = []) {
  return providers.filter((p) => p.kind === "llm" && p.enabled !== false);
}

/** True for a connector that is a language model. */
export function isModelConnector(connector, providers = []) {
  return providers.some((p) => p.id === connector && p.kind === "llm");
}

/** Apps to offer: enabled, with at least one enabled operation. Models are offered under AI. */
export function pickerProviders(providers = []) {
  return providers
    .filter((p) => p.enabled !== false && p.kind !== "llm")
    .map((p) => ({ ...p, operations: p.operations.filter((o) => o.enabled !== false) }))
    .filter((p) => p.operations.length > 0);
}

/** Operations grouped by what they act on, in the catalog's order. */
export function groupOperations(operations = []) {
  const groups = new Map();
  for (const op of operations) {
    if (!groups.has(op.group)) groups.set(op.group, []);
    groups.get(op.group).push(op);
  }
  return [...groups.entries()].map(([group, ops]) => ({ group, operations: ops }));
}

/** The block's (or operation's) settings for one field, by name. */
export function fieldSettings(block, name) {
  return block?.fields?.find((f) => f.name === name) ?? null;
}

/**
 * A new node's config: the type's defaults, then the block's preset values.
 * Action blocks also preset the skill.
 */
export function configFromBlock(block, base) {
  const config = structuredClone(base);
  if (!block) return config;
  if (block.executor === "action") {
    if (block.skill) config.skill = block.skill;
    config.fields = { ...(config.fields ?? {}) };
    for (const f of block.fields ?? []) {
      if (f.default !== null && f.default !== undefined) config.fields[f.name] = f.default;
    }
  } else {
    for (const f of block.fields ?? []) {
      if (f.default !== null && f.default !== undefined) config[f.name] = f.default;
    }
  }
  // Answer fields are a list; a block's default is typed as "a, b".
  if (typeof config.outputFields === "string") config.outputFields = splitList(config.outputFields);
  return config;
}

/** "category, reply" → ["category", "reply"]. */
export function splitList(text) {
  return String(text ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}
