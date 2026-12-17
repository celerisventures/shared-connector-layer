// Same four names as the server's TRIGGER_FIELDS (platform/server/src/workflows/validate.js).
export const TRIGGER_FIELDS = ["from", "subject", "body", "messageId"];

// What a skill hands back, as the connector service replies (checked against the fake
// Gmail adapter: message_id, thread_id, sent_at). Unknown skills offer none.
const ACTION_OUTPUTS = {
  "email.send": ["message_id", "thread_id", "sent_at"],
  "email.reply": ["message_id", "thread_id", "sent_at"],
};

const DEFAULT_NAMES = {
  trigger: "New email",
  condition: "Condition",
  action: "Action",
  end: "End",
};

function defaultConfig(type) {
  switch (type) {
    case "trigger":
      return { source: "email" };
    case "condition":
      return {
        field: "{{trigger.subject}} {{trigger.body}}",
        operator: "contains",
        value: "",
      };
    case "action":
      return { connectionId: "", skill: "", fields: {} };
    default:
      return { result: "" };
  }
}

/** A new flow node with the first free id of the form `<type>-<n>`. */
export function newNode(type, existingIds, position) {
  let id = "trigger";
  if (type !== "trigger") {
    let n = 1;
    while (existingIds.includes(`${type}-${n}`)) n += 1;
    id = `${type}-${n}`;
  }
  return {
    id,
    type,
    name: DEFAULT_NAMES[type] ?? type,
    config: defaultConfig(type),
    position: { x: position?.x ?? 0, y: position?.y ?? 0 },
  };
}

/** Flow JSON → React Flow nodes and edges. */
export function toRf(flow) {
  const nodes = (flow.nodes || []).map((n) => ({
    id: n.id,
    type: "flowNode",
    position: n.position ?? { x: 0, y: 0 },
    deletable: n.type !== "trigger",
    data: { flowType: n.type, name: n.name ?? n.id, config: n.config ?? {} },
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

/** `{{node.field}}` strings a node may use: only nodes that run before it. */
export function referenceOptions(flow, nodeId) {
  const out = [];
  for (const node of flow.nodes || []) {
    if (!ancestors(flow, nodeId).has(node.id)) continue;
    if (node.type === "trigger") {
      for (const f of TRIGGER_FIELDS) out.push(`{{${node.id}.${f}}}`);
    } else if (node.type === "condition") {
      out.push(`{{${node.id}.matched}}`);
    } else if (node.type === "action") {
      for (const field of ACTION_OUTPUTS[node.config?.skill] ?? []) {
        out.push(`{{${node.id}.${field}}}`);
      }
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
