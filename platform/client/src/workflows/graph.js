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
      const connector = connectorOf(node.config?.connectionId);
      for (const f of actionFieldsOf(catalog, connector, node.config?.skill)) {
        out.push(`{{${node.id}.${f}}}`);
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
