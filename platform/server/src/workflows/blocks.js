/**
 * Workflow blocks: the palette entries the editor offers, stored in MongoDB.
 *
 * A block says how a logic step (trigger, condition, end) looks and what its
 * form asks for. What the step does is its executor (`nodeTypes.js`), which
 * stays in code. A block can relabel, preset, hide or require the executor's
 * fields, but it cannot add behaviour. App steps are in `providers.js`.
 *
 * The built-ins below are seeded once, if missing, and never overwritten, so
 * an admin's edits stick. A saved flow keeps its own config, so changing or
 * removing a block never breaks a flow that already uses it.
 */
import { NodeDefinition } from "../models/NodeDefinition.js";
import { ENABLED_ACTIONS, getAllowedAction } from "../connector/policy.js";
import { NODE_TYPES } from "./nodeTypes.js";

export const EXECUTORS = ["trigger", "condition", "action", "agent", "end"];
/**
 * Executors an admin may build new blocks on. There is one trigger, and
 * actions are offered per app (see `providers.js`), not as blocks. An agent
 * block is a preset AI step, e.g. "Classify an email" with its task written.
 */
export const CREATABLE_EXECUTORS = ["condition", "agent", "end"];

export const ICON_NAMES = [
  "mail",
  "branch",
  "send",
  "flag",
  "reply",
  "chat",
  "ticket",
  "calendar",
  "file",
  "user",
  "bolt",
  "globe",
  "tag",
  "bell",
  "sparkle",
];

export const COLOR_NAMES = [
  "blue",
  "violet",
  "green",
  "gray",
  "amber",
  "rose",
  "teal",
  "indigo",
];

export const BLOCK_KEY_RE = /^[a-z][a-z0-9-]{1,39}$/;
const FIELD_NAME_RE = /^[A-Za-z][A-Za-z0-9_]{0,40}$/;
const DEFAULT_MATCH = "{{trigger.subject}} {{trigger.text}}";

export const BUILTIN_BLOCKS = [
  {
    key: "trigger",
    executor: "trigger",
    label: "New email",
    description: "Starts the workflow each time a new email arrives.",
    icon: "mail",
    color: "blue",
    order: 0,
    fields: [{ name: "source", label: "Source", help: "The event that starts this workflow." }],
  },
  {
    key: "condition",
    executor: "condition",
    label: "Condition",
    description: "Check the email for a keyword",
    icon: "branch",
    color: "violet",
    order: 10,
    fields: [
      {
        name: "field",
        label: "Field to check",
        help: "Insert email fields with the picker below, e.g. {{trigger.subject}}.",
        default: DEFAULT_MATCH,
      },
      { name: "operator", label: "Operator", default: "contains" },
      { name: "value", label: "Value (keyword)", help: "Not case-sensitive." },
    ],
  },
  {
    key: "agent",
    executor: "agent",
    label: "AI agent",
    description: "A model reads, decides and can use your apps",
    icon: "sparkle",
    color: "indigo",
    order: 50,
    fields: [
      {
        name: "system",
        label: "Instructions",
        help: "Who the agent is and the rules it follows. Applies to every run.",
      },
      {
        name: "prompt",
        label: "Task",
        help: "What to do this time. Insert email fields, e.g. {{trigger.text}}.",
        default: "Read this email and decide what to do.\n\nFrom: {{trigger.sender}}\nSubject: {{trigger.subject}}\n\n{{trigger.text}}",
      },
      {
        name: "outputFields",
        label: "Answer fields",
        help: "Names the agent must fill in, e.g. category, reply. Later steps use {{agent-1.category}}.",
      },
      { name: "maxTurns", label: "Most turns", help: "How many times it may call the model (1 to 10).", default: "6" },
    ],
  },
  {
    key: "end",
    executor: "end",
    label: "End",
    description: "Finish the run with a result",
    icon: "flag",
    color: "gray",
    order: 90,
    fields: [
      {
        name: "result",
        label: "Result message",
        help: "Recorded in the run when the workflow ends here.",
      },
    ],
  },
];

const BUILTIN_BY_KEY = new Map(BUILTIN_BLOCKS.map((b) => [b.key, b]));

/** Adds any built-in block that is missing. Never changes one that exists. */
export async function ensureBuiltinBlocks() {
  // Actions moved to apps and their operations: drop the old built-in action
  // blocks. Flows made from them keep their own config and still run.
  await NodeDefinition.deleteMany({ builtin: true, executor: "action" });
  try {
    await NodeDefinition.bulkWrite(
      BUILTIN_BLOCKS.map((block) => ({
        updateOne: {
          filter: { key: block.key },
          update: { $setOnInsert: { ...defaultsFor(block), builtin: true } },
          upsert: true,
        },
      })),
      { ordered: false },
    );
  } catch (err) {
    // Two requests seeding at once: the unique key makes one of them lose.
    if (err?.code !== 11000 && !err?.writeErrors?.every?.((e) => e.code === 11000)) throw err;
  }
}

function defaultsFor(block) {
  return {
    description: "",
    icon: "bolt",
    color: "gray",
    order: 100,
    enabled: true,
    connector: null,
    skill: null,
    fields: [],
    ...structuredClone(block),
  };
}

export function plainBlock(doc) {
  return {
    key: doc.key,
    executor: doc.executor,
    label: doc.label,
    description: doc.description ?? "",
    icon: doc.icon,
    color: doc.color,
    order: doc.order,
    enabled: doc.enabled !== false,
    builtin: Boolean(doc.builtin),
    connector: doc.connector ?? null,
    skill: doc.skill ?? null,
    fields: (doc.fields ?? []).map((f) => ({
      name: f.name,
      label: f.label ?? null,
      help: f.help ?? null,
      default: f.default ?? null,
      hidden: Boolean(f.hidden),
      required: Boolean(f.required),
      ...(f.options?.length ? { options: [...f.options] } : {}),
    })),
    updatedAt: doc.updatedAt?.toISOString?.() ?? null,
  };
}

export async function listBlocks() {
  await ensureBuiltinBlocks();
  const docs = await NodeDefinition.find({}).sort({ order: 1, label: 1 });
  return docs.map(plainBlock);
}

/** The original settings of a built-in block, to reset it. */
export function builtinDefaults(key) {
  const block = BUILTIN_BY_KEY.get(key);
  return block ? { ...defaultsFor(block), builtin: true } : null;
}

/** The executor's own fields: name → { type, options, required }. */
function executorFields(executor) {
  const out = new Map();
  for (const f of NODE_TYPES[executor]?.configSchema?.fields ?? []) {
    out.set(f.name, f);
  }
  return out;
}

/** Every input the skill takes, on any connector Bridge offers it on. */
function skillInputs(catalog, connector, skill) {
  if (!catalog || !skill) return null;
  const connectors = connector ? [connector] : Object.keys(ENABLED_ACTIONS);
  const out = new Map();
  let found = false;
  for (const c of connectors) {
    const described = getAllowedAction(catalog, c, skill);
    if (!described) continue;
    found = true;
    for (const f of described.fields ?? []) if (!out.has(f.name)) out.set(f.name, f);
  }
  return found ? out : new Map();
}

function str(value, max) {
  if (value === undefined || value === null) return null;
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim();
  return trimmed ? trimmed.slice(0, max) : null;
}

/**
 * Checks what an admin sent and returns the block to store.
 *
 * `existing` is the stored block when editing (its key and executor cannot
 * change). `catalog`, when reachable, lets connector, skill and field names
 * be checked against what the Connector Service offers; without it they are
 * checked for shape only.
 */
export function cleanBlock(body, { existing = null, catalog = null } = {}) {
  const problems = [];
  const key = existing ? existing.key : body?.key;
  const executor = existing ? existing.executor : body?.executor;

  if (!existing) {
    if (typeof key !== "string" || !BLOCK_KEY_RE.test(key)) {
      problems.push("Key: use a lowercase letter, then lowercase letters, digits or hyphens (2 to 40)");
    } else if (EXECUTORS.includes(key) || BUILTIN_BY_KEY.has(key)) {
      problems.push(`Key "${key}" is reserved`);
    }
    if (!CREATABLE_EXECUTORS.includes(executor)) {
      problems.push(`Executor must be one of ${CREATABLE_EXECUTORS.join(", ")}`);
    }
  }

  const label = str(body?.label, 60);
  if (!label) problems.push("Label is required");
  const description = str(body?.description, 200) ?? "";
  if (description === undefined) problems.push("Description must be text");

  const icon = body?.icon ?? existing?.icon ?? "bolt";
  if (!ICON_NAMES.includes(icon)) problems.push(`Icon must be one of ${ICON_NAMES.join(", ")}`);
  const color = body?.color ?? existing?.color ?? "gray";
  if (!COLOR_NAMES.includes(color)) problems.push(`Colour must be one of ${COLOR_NAMES.join(", ")}`);

  let order = body?.order ?? existing?.order ?? 100;
  order = Number(order);
  if (!Number.isInteger(order) || order < -1000 || order > 1000) {
    problems.push("Order must be a whole number between -1000 and 1000");
  }

  const enabled = body?.enabled === undefined ? existing?.enabled !== false : body.enabled === true;
  if (executor === "trigger" && !enabled) problems.push("The trigger block cannot be disabled");

  let connector = null;
  let skill = null;
  if (executor === "action") {
    connector = str(body?.connector, 40);
    skill = str(body?.skill, 80);
    if (connector === undefined || skill === undefined) {
      problems.push("Connector and skill must be text");
    } else {
      if (connector && !ENABLED_ACTIONS[connector]) {
        problems.push(`Bridge offers no actions on "${connector}"`);
      }
      if (skill && catalog) {
        const inputs = skillInputs(catalog, connector, skill);
        if (!inputs || inputs.size === 0) {
          problems.push(
            connector
              ? `"${connector}" has no skill "${skill}" that Bridge offers`
              : `No connector offers the skill "${skill}"`,
          );
        }
      }
    }
  } else if (body?.connector || body?.skill) {
    problems.push("Only action blocks can preset a connector or skill");
  }

  const known =
    executor === "action"
      ? skillInputs(catalog, connector || null, skill || null)
      : executorFields(executor);
  const fields = cleanFields(body?.fields ?? [], known, problems, {
    what: executor === "action" ? `the skill "${skill}"` : `a ${executor}`,
    // An account belongs to whoever builds the flow, so a block cannot preset one.
    reserved:
      executor === "action"
        ? ["connectionId", "skill", "fields"]
        : executor === "agent"
          ? ["connectionId", "tools"]
          : [],
  });

  return {
    problems,
    block: {
      key,
      executor,
      label,
      description,
      icon,
      color,
      order,
      enabled,
      connector: connector || null,
      skill: skill || null,
      fields,
    },
  };
}

/**
 * Checks per-field settings (label, help, default, hidden, required,
 * options) against the fields they tune. `known` maps a field name to its
 * definition, or is null when the names cannot be checked. Problems are
 * pushed onto `problems`; the clean list is returned.
 */
export function cleanFields(list, known, problems, { what = "it", reserved = [] } = {}) {
  const fields = [];
  const seen = new Set();
  if (!Array.isArray(list) || list.length > 30) {
    problems.push("Fields must be a list of at most 30");
  } else {
    for (const raw of list) {
      const name = raw?.name;
      if (typeof name !== "string" || !FIELD_NAME_RE.test(name)) {
        problems.push(`Field "${name}": invalid name`);
        continue;
      }
      if (seen.has(name)) {
        problems.push(`Field "${name}" is listed twice`);
        continue;
      }
      seen.add(name);
      if (reserved.includes(name)) {
        problems.push(`Field "${name}" is chosen in each workflow and cannot be preset on a block`);
        continue;
      }
      // Without a known list (catalog unreachable), only the shape is checked.
      const base = known ? known.get(name) : undefined;
      if (known && !base) {
        problems.push(
          `Field "${name}": ${what} has no such ${reserved.length ? "input" : "setting"}`,
        );
        continue;
      }

      const fieldLabel = str(raw.label, 60);
      const help = str(raw.help, 200);
      if (fieldLabel === undefined || help === undefined) {
        problems.push(`Field "${name}": label and help must be text`);
        continue;
      }
      let value = raw.default ?? null;
      if (value !== null && !["string", "number", "boolean"].includes(typeof value)) {
        problems.push(`Field "${name}": the default must be text, a number or true/false`);
        continue;
      }
      if (typeof value === "string") value = value.slice(0, 2000);
      if (value === "") value = null;

      let options;
      if (raw.options !== undefined && raw.options !== null) {
        if (base?.type !== "select" || !Array.isArray(raw.options)) {
          problems.push(`Field "${name}": only a choice list can limit its options`);
          continue;
        }
        options = raw.options.filter((o) => typeof o === "string");
        const allowed = base.options ?? [];
        const bad = options.filter((o) => !allowed.includes(o));
        if (bad.length || !options.length) {
          problems.push(`Field "${name}": options must be some of ${allowed.join(", ")}`);
          continue;
        }
      }
      const choices = options ?? base?.options;
      if (value !== null && choices && !choices.includes(String(value))) {
        problems.push(`Field "${name}": the default must be one of ${choices.join(", ")}`);
        continue;
      }

      const hidden = raw.hidden === true;
      const required = raw.required === true;
      if (hidden && value === null && (base?.required || required)) {
        problems.push(`Field "${name}": give it a default before hiding it, since it is required`);
        continue;
      }

      fields.push({
        name,
        label: fieldLabel,
        help,
        default: value,
        hidden,
        required,
        ...(options ? { options } : {}),
      });
    }
  }

  return fields;
}
