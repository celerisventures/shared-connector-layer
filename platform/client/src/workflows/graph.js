import { configFromBlock } from "./blocks.js";

/**
 * The fields a node offers come from the catalog `GET /api/node-types`
 * returns, which the Connector Service derives from what it actually sends.
 * Nothing is listed here: a connector gaining a field needs no change in the
 * client.
 */

const DEFAULT_NAMES = {
  trigger: "New email",
  condition: "Condition",
  action: "Action",
  agent: "AI agent",
  end: "End",
};

function defaultConfig(type) {
  switch (type) {
    case "trigger":
      return { source: "email" };
    case "condition":
      return {
        field: "{{trigger.subject}} {{trigger.text}}",
        operator: "contains",
        value: "",
      };
    case "action":
      return { connectionId: "", skill: "", fields: {} };
    case "agent":
      return { connectionId: "", model: "", system: "", prompt: "", tools: [], outputFields: [], maxTurns: 6 };
    default:
      return { result: "" };
  }
}

/**
 * A new flow node with the first free id of the form `<prefix>-<n>`.
 *
 * With a `block` (from the database), the node takes the block's name and
 * preset config, is numbered after the block's key, and remembers the block
 * for its look and form. Its `type` is the block's executor: that is what runs.
 */
export function newNode(type, existingIds, position, block = null) {
  let id = "trigger";
  if (type !== "trigger") {
    const prefix = block && block.key !== type ? block.key : type;
    let n = 1;
    while (existingIds.includes(`${prefix}-${n}`)) n += 1;
    id = `${prefix}-${n}`;
  }
  return {
    id,
    type,
    ...(block && block.key !== type ? { block: block.key } : {}),
    name: block?.label ?? DEFAULT_NAMES[type] ?? type,
    config: configFromBlock(block, defaultConfig(type)),
    position: { x: position?.x ?? 0, y: position?.y ?? 0 },
  };
}

/**
 * A new action step for one app's operation, as the node picker adds it.
 *
 * Numbered after the app (`gmail-1`), named after the operation, with the
 * operation's preset field values. When the person has exactly one account
 * for the app, it is chosen for them.
 */
export function newActionNode(provider, operation, existingIds, position, connections = []) {
  // Without an operation, the step is the app alone: its dialog asks which
  // action to run.
  let n = 1;
  while (existingIds.includes(`${provider.id}-${n}`)) n += 1;
  const accounts = connections.filter((c) => c.connector === provider.id);
  const fields = {};
  for (const f of operation?.fields ?? []) {
    if (f.default !== null && f.default !== undefined) fields[f.name] = f.default;
  }
  return {
    id: `${provider.id}-${n}`,
    type: "action",
    provider: provider.id,
    name: operation?.label ?? provider.label,
    config: {
      connectionId: accounts.length === 1 ? accounts[0].id : "",
      skill: operation?.skill ?? "",
      fields,
    },
    position: { x: position?.x ?? 0, y: position?.y ?? 0 },
  };
}

/**
 * A new AI agent step. `provider` is the model provider picked (Anthropic…),
 * or null for an admin's preset, whose dialog then offers every model
 * account. When the person has exactly one account that fits, it is chosen.
 */
export function newAgentNode(
  provider,
  block,
  existingIds,
  position,
  connections = [],
  modelConnectors = [],
  { emailTrigger = true } = {},
) {
  const node = newNode("agent", existingIds, position, block);
  const fits = connections.filter((c) =>
    provider ? c.connector === provider.id : modelConnectors.includes(c.connector),
  );
  const config = { ...node.config, connectionId: fits.length === 1 ? fits[0].id : "" };
  // A preset task that reads the email would fail under a manual trigger.
  if (!emailTrigger && /\{\{\s*trigger\./.test(config.prompt ?? "")) config.prompt = "";
  const preset = block && block.key !== "agent";
  return {
    ...node,
    ...(provider ? { provider: provider.id } : {}),
    // "Anthropic agent" reads better than "AI agent" under the "AI agent" label.
    name: provider && !preset ? `${provider.label} agent` : node.name,
    config,
  };
}

/**
 * The trigger the person picked to start the flow. There is one, always with
 * the id "trigger" (the engine starts there). An email trigger remembers its
 * app (Gmail, Outlook) for its look.
 */
export function newTriggerNode(source, provider, position) {
  return {
    id: "trigger",
    type: "trigger",
    ...(provider ? { provider: provider.id } : {}),
    name: source === "manual" ? "Run manually" : "New email",
    config: { source },
    position: { x: position?.x ?? 0, y: position?.y ?? 0 },
  };
}

/** Flow JSON → React Flow nodes and edges. */
export function toRf(flow) {
  const nodes = (flow.nodes || []).map((n) => ({
    id: n.id,
    type: "flowNode",
    position: n.position ?? { x: 0, y: 0 },
    // The trigger can go too: the person can then pick another.
    deletable: true,
    data: {
      flowType: n.type,
      ...(n.block ? { block: n.block } : {}),
      ...(n.provider ? { provider: n.provider } : {}),
      name: n.name ?? n.id,
      config: n.config ?? {},
    },
  }));
  const edges = (flow.edges || []).map((e) => ({
    id: `${e.from}-${e.branch ?? "out"}-${e.to}`,
    source: e.from,
    target: e.to,
    sourceHandle: e.branch ?? null,
  }));
  return { nodes, edges };
}

/** React Flow nodes and edges → flow JSON (keeps the rest of `base`). */
export function fromRf({ nodes, edges }, base = {}) {
  return {
    ...base,
    nodes: nodes.map((n) => ({
      id: n.id,
      type: n.data.flowType,
      ...(n.data.block ? { block: n.data.block } : {}),
      ...(n.data.provider ? { provider: n.data.provider } : {}),
      name: n.data.name,
      config: n.data.config,
      position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
    })),
    edges: edges.map((e) => ({
      from: e.source,
      to: e.target,
      ...(e.sourceHandle ? { branch: e.sourceHandle } : {}),
    })),
  };
}

function ancestors(flow, nodeId) {
  const seen = new Set();
  const stack = [nodeId];
  while (stack.length) {
    const cur = stack.pop();
    for (const e of flow.edges || []) {
      if (e.to === cur && !seen.has(e.from)) {
        seen.add(e.from);
        stack.push(e.from);
      }
    }
  }
  return seen;
}

/** The field names of a catalog type, following `output.ref`. */
function fieldsOfOutput(catalog, output) {
  const inner = output?.of ?? output;
  const described = inner?.ref ? catalog?.types?.[inner.ref] : null;
  return described ? Object.keys(described.fields) : [];
}

/** The fields a trigger of this source hands on. */
export function triggerFieldsOf(catalog, source = "email") {
  const trigger = (catalog?.triggers || []).find((t) => t.source === source);
  return trigger?.fields ?? [];
}

/** The fields one action's result has, for a connection of this connector. */
export function actionFieldsOf(catalog, connector, skill) {
  const output = catalog?.actions?.[connector]?.[skill]?.output;
  return fieldsOfOutput(catalog, output);
}

/**
 * `{{node.field}}` strings a node may use: only nodes that run before it.
 *
 * `catalog` is what `GET /api/node-types` returned. `connectorOf` maps a
 * connection id to its connector, since the same skill on two connectors can
 * return different shapes. Without a catalog the list is empty rather than
 * wrong.
 */
export function referenceOptions(flow, nodeId, catalog = null, connectorOf = () => null) {
  const out = [];
  const before = ancestors(flow, nodeId);
  for (const node of flow.nodes || []) {
    if (!before.has(node.id)) continue;
    if (node.type === "trigger") {
      for (const f of triggerFieldsOf(catalog, node.config?.source)) {
        out.push(`{{${node.id}.${f}}}`);
      }
    } else if (node.type === "condition") {
      out.push(`{{${node.id}.matched}}`);
    } else if (node.type === "action") {
      // The step's app is known before an account is chosen.
      const connector = connectorOf(node.config?.connectionId) ?? node.provider ?? null;
      for (const f of actionFieldsOf(catalog, connector, node.config?.skill)) {
        out.push(`{{${node.id}.${f}}}`);
      }
    } else if (node.type === "agent") {
      // Its answer fields first: those are what later steps usually want.
      for (const f of node.config?.outputFields ?? []) out.push(`{{${node.id}.${f}}}`);
      out.push(`{{${node.id}.text}}`);
    }
  }
  return out;
}

/** Which canvas nodes a run touched, and which one failed. */
export function highlightRun(steps) {
  const visitedIds = new Set();
  let failedId = null;
  for (const step of steps || []) {
    visitedIds.add(step.nodeId);
    if (step.error) failedId = step.nodeId;
  }
  return { visitedIds, failedId };
}

/** The edges a run went along, as `from->to` keys, from consecutive steps. */
export function visitedEdges(steps) {
  const out = new Set();
  const list = steps || [];
  for (let i = 1; i < list.length; i += 1) {
    out.add(`${list[i - 1].nodeId}->${list[i].nodeId}`);
  }
  return out;
}

const DEFAULT_MATCH = "{{trigger.subject}} {{trigger.text}}";

/** `{{trigger.subject}}` → "subject"; the template's default → "subject or body". */
function describeField(field) {
  const value = String(field ?? "").trim();
  if (!value || value === DEFAULT_MATCH) return "Subject or body";
  const refs = [...value.matchAll(/\{\{\s*([A-Za-z][\w-]*)\.([\w.]+)\s*\}\}/g)];
  if (refs.length && value.replace(/\{\{[^}]*\}\}/g, "").trim() === "") {
    return refs.map(([, , path]) => (path === "text" ? "body" : path)).join(" or ");
  }
  return value.length > 28 ? `${value.slice(0, 27)}…` : value;
}

function shorten(text, max = 40) {
  const value = String(text ?? "").trim();
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

/** One line under a node's name, saying what it does. */
export function nodeSummary(node, connections = []) {
  const config = node?.config ?? {};
  switch (node?.type) {
    case "trigger":
      return config.source === "manual" ? "When you click Run" : "When a new email arrives";
    case "condition": {
      const value = String(config.value ?? "").trim();
      if (!value) return `${describeField(config.field)} ${config.operator ?? "contains"} …`;
      return `${describeField(config.field)} ${config.operator ?? "contains"} “${shorten(value, 20)}”`;
    }
    case "action": {
      const connection = connections.find((c) => c.id === config.connectionId);
      const parts = [config.skill || "Choose an action"];
      if (connection) parts.push(connection.accountLabel || connection.connector);
      return parts.join(" · ");
    }
    case "agent": {
      if (!config.model) return "Choose a model";
      const tools = (config.tools ?? []).length;
      return tools ? `${config.model} · ${tools} tool${tools === 1 ? "" : "s"}` : config.model;
    }
    case "end":
      return shorten(config.result) || "Finish";
    default:
      return "";
  }
}

/**
 * What still needs doing before the flow can run well, per node.
 *
 * Advisory only: the server's validator is what refuses a save. These catch
 * the common slips (an action with no account, a box left unconnected) while
 * the person is still on the canvas.
 */
export function flowProblems(flow, { connections = [], actions = {} } = {}) {
  const problems = [];
  const nodes = flow?.nodes || [];
  const edges = flow?.edges || [];
  const hasIncoming = new Set(edges.map((e) => e.to));
  const outgoing = new Map();
  for (const e of edges) {
    if (!outgoing.has(e.from)) outgoing.set(e.from, new Set());
    outgoing.get(e.from).add(e.branch ?? "out");
  }

  // No trigger yet: the one thing to do first. (`nodeId: null` = the flow.)
  if (!nodes.some((n) => n.type === "trigger")) {
    problems.push({ nodeId: null, message: "Add a trigger to start the workflow" });
  }

  for (const node of nodes) {
    const config = node.config ?? {};
    const add = (message) => problems.push({ nodeId: node.id, message });

    if (node.type !== "trigger" && !hasIncoming.has(node.id)) {
      add("Not connected: nothing leads to this step");
    }
    if (node.type === "condition") {
      if (!String(config.value ?? "").trim()) add("Add a keyword to look for");
      const out = outgoing.get(node.id) ?? new Set();
      if (!out.has("true") && !out.has("false")) add("Connect the yes and no paths");
    }
    if (node.type === "trigger" && !outgoing.has(node.id)) {
      add("Add a first step after the trigger");
    } else if ((node.type === "action" || node.type === "agent") && !outgoing.has(node.id)) {
      add("Connect this to a next step");
    }
    if (node.type === "agent") {
      if (!config.connectionId) add("Choose a model account");
      else if (!connections.some((c) => c.id === config.connectionId)) {
        add("The chosen model account is no longer connected");
      }
      if (!config.model) add("Choose a model");
      if (!String(config.prompt ?? "").trim()) add("Write the task");
      const gone = (config.tools ?? []).filter((t) => !connections.some((c) => c.id === t.connectionId));
      if (gone.length) add("A tool's account is no longer connected");
    }
    if (node.type === "action") {
      const connection = connections.find((c) => c.id === config.connectionId);
      if (!config.skill) {
        add("Choose an action");
      } else if (!config.connectionId) {
        add("Choose an account");
      } else if (!connection) {
        add("The chosen account is no longer connected");
      } else {
        const skill = actions?.[connection.connector]?.[config.skill];
        for (const field of skill?.fields ?? []) {
          const value = config.fields?.[field.name];
          if (field.required && (value === undefined || String(value).trim() === "")) {
            add(`Fill in ${field.name}`);
          }
        }
      }
    }
  }
  return problems;
}

export const LAYOUT = { colWidth: 300, rowHeight: 130 };
const BRANCH_ORDER = { true: 0, out: 1, false: 2 };

/**
 * Left-to-right tree layout: each step one column right of the step before
 * it, branches stacked, a parent centred on its children. Steps reached from
 * two places sit under the first. Returns `{ [nodeId]: {x, y} }`.
 */
export function autoLayout(flow, { colWidth = LAYOUT.colWidth, rowHeight = LAYOUT.rowHeight } = {}) {
  const nodes = flow?.nodes || [];
  const edges = flow?.edges || [];
  const ids = new Set(nodes.map((n) => n.id));
  const kids = new Map();
  const hasIncoming = new Set();
  for (const e of edges) {
    if (!ids.has(e.from) || !ids.has(e.to)) continue;
    if (!kids.has(e.from)) kids.set(e.from, []);
    kids.get(e.from).push(e);
    hasIncoming.add(e.to);
  }
  for (const list of kids.values()) {
    list.sort((a, b) => BRANCH_ORDER[a.branch ?? "out"] - BRANCH_ORDER[b.branch ?? "out"]);
  }

  const out = {};
  const seen = new Set();
  let row = 0;

  function place(id, depth) {
    seen.add(id);
    const children = (kids.get(id) || []).map((e) => e.to).filter((c) => !seen.has(c));
    // Claim them first, so a later sibling does not pull a shared child away.
    children.forEach((c) => seen.add(c));
    let y;
    if (!children.length) {
      y = row * rowHeight;
      row += 1;
    } else {
      const ys = children.map((c) => place(c, depth + 1));
      y = (ys[0] + ys[ys.length - 1]) / 2;
    }
    out[id] = { x: depth * colWidth, y };
    return y;
  }

  const roots = [
    ...nodes.filter((n) => n.type === "trigger"),
    ...nodes.filter((n) => n.type !== "trigger" && !hasIncoming.has(n.id)),
    ...nodes,
  ];
  for (const n of roots) {
    if (!seen.has(n.id)) {
      if (row > 0 && n.type !== "trigger") row += 0.5; // a little air before a loose group
      place(n.id, 0);
    }
  }
  return out;
}

/** True when two boxes sit on top of each other, as old, tighter layouts do. */
export function looksCramped(nodes, { minDx = 250, minDy = 100 } = {}) {
  const list = nodes || [];
  for (let i = 0; i < list.length; i += 1) {
    for (let j = i + 1; j < list.length; j += 1) {
      const a = list[i].position ?? { x: 0, y: 0 };
      const b = list[j].position ?? { x: 0, y: 0 };
      if (Math.abs(a.x - b.x) < minDx && Math.abs(a.y - b.y) < minDy) return true;
    }
  }
  return false;
}

const MAX_DEPTH = 3;

/** Catalog field specs → a tree the input panel shows: `{ key, path, type, children? }`. */
function describeFields(types, fields, prefix, depth) {
  return Object.entries(fields ?? {}).map(([key, spec]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    return describeSpec(types, key, spec, path, depth);
  });
}

function describeSpec(types, key, spec, path, depth) {
  const type = spec?.type ?? "text";
  if (spec?.ref) {
    const inner = types?.[spec.ref]?.fields;
    return {
      key,
      path,
      type: "object",
      ...(inner && depth < MAX_DEPTH ? { children: describeFields(types, inner, path, depth + 1) } : {}),
    };
  }
  if (type === "list" && spec?.of?.ref && depth < MAX_DEPTH) {
    // Lists show their first item: `{{node.items.0.subject}}`.
    return { key, path, type: "list", children: [describeSpec(types, "first item", spec.of, `${path}.0`, depth + 1)] };
  }
  return { key, path, type };
}

/** The value at `a.b.0.c` inside a step's output, or undefined. */
export function valueAt(output, path) {
  let value = output;
  for (const part of String(path).split(".")) {
    if (value === null || typeof value !== "object" || !(part in value)) return undefined;
    value = value[part];
  }
  return value;
}

/**
 * What each earlier step hands on, nearest first, for the node dialog's input
 * panel: the fields its output has (from the catalog) and, when the flow has
 * run in this session, the values it actually had.
 */
export function inputSources(flow, nodeId, catalog = null, connectorOf = () => null, steps = []) {
  const types = catalog?.types ?? {};
  // Distance back from this node, so the step right before it comes first.
  const distance = new Map();
  let frontier = [nodeId];
  for (let d = 1; frontier.length; d += 1) {
    const next = [];
    for (const id of frontier) {
      for (const e of flow.edges || []) {
        if (e.to === id && !distance.has(e.from) && e.from !== nodeId) {
          distance.set(e.from, d);
          next.push(e.from);
        }
      }
    }
    frontier = next;
  }
  const outputs = new Map((steps ?? []).filter((s) => !s.error).map((s) => [s.nodeId, s.output]));

  return (flow.nodes || [])
    .filter((n) => distance.has(n.id))
    .sort((a, b) => distance.get(a.id) - distance.get(b.id))
    .map((node) => {
      let fields = [];
      if (node.type === "trigger") {
        const trigger = (catalog?.triggers || []).find((t) => t.source === node.config?.source);
        const typed = trigger?.type ? types[trigger.type]?.fields : null;
        fields = typed
          ? describeFields(types, typed, "", 1)
          : (trigger?.fields ?? []).map((f) => ({ key: f, path: f, type: "text" }));
      } else if (node.type === "condition") {
        fields = [{ key: "matched", path: "matched", type: "boolean" }];
      } else if (node.type === "action") {
        const connector = connectorOf(node.config?.connectionId) ?? node.provider ?? null;
        const output = catalog?.actions?.[connector]?.[node.config?.skill]?.output;
        if (output?.type === "list") {
          fields = [describeSpec(types, "first item", output.of, "0", 1)];
        } else if (output?.ref) {
          fields = describeFields(types, types[output.ref]?.fields, "", 1);
        }
      } else if (node.type === "agent") {
        fields = [
          ...(node.config?.outputFields ?? []).map((f) => ({ key: f, path: f, type: "text" })),
          { key: "text", path: "text", type: "text" },
          { key: "toolCalls", path: "toolCalls", type: "list" },
        ];
      }
      return {
        nodeId: node.id,
        name: node.name ?? node.id,
        type: node.type,
        source: node.config?.source ?? null,
        provider: node.provider ?? null,
        fields,
        output: outputs.has(node.id) ? outputs.get(node.id) : null,
      };
    });
}
