import { NODE_ID_RE, findRefs, stripRefs } from "./refs.js";

export const NODE_TYPE_NAMES = ["trigger", "condition", "action", "end"];
export const CONDITION_OPERATORS = ["contains", "not contains", "equals"];
const MAX_NODES = 50;
const MAX_EDGES = 2 * MAX_NODES;

function stringsIn(value, out = []) {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) value.forEach((v) => stringsIn(v, out));
  else if (value && typeof value === "object") {
    Object.values(value).forEach((v) => stringsIn(v, out));
  }
  return out;
}

function hasCycle(ids, edges) {
  const next = new Map(ids.map((id) => [id, []]));
  for (const e of edges) if (next.has(e.from)) next.get(e.from).push(e.to);
  const state = new Map(); // 1 = in progress, 2 = done
  const visit = (id) => {
    if (state.get(id) === 1) return true;
    if (state.get(id) === 2 || !next.has(id)) return false;
    state.set(id, 1);
    for (const to of next.get(id)) if (visit(to)) return true;
    state.set(id, 2);
    return false;
  };
  return ids.some(visit);
}

function incomingMap(edges) {
  const incoming = new Map();
  for (const e of edges) {
    if (!incoming.has(e.to)) incoming.set(e.to, []);
    incoming.get(e.to).push(e.from);
  }
  return incoming;
}

function ancestorsOf(id, incoming) {
  const seen = new Set();
  const stack = [id];
  while (stack.length) {
    for (const from of incoming.get(stack.pop()) ?? []) {
      if (!seen.has(from)) {
        seen.add(from);
        stack.push(from);
      }
    }
  }
  return seen;
}

/**
 * Problems with a flow, as readable messages. `[]` means valid.
 *
 * `triggerFields` are the names `{{trigger.…}}` may use, from the Connector
 * Service's catalog (see `triggers.js`). Leave it out, or pass null, where
 * they are not known: the other checks still run, and a trigger reference is
 * then let through rather than wrongly rejected.
 */
export function validateFlow(flow, { forRun = false, triggerFields = null } = {}) {
  const problems = [];
  const nodes = Array.isArray(flow?.nodes) ? flow.nodes : [];
  const edges = Array.isArray(flow?.edges) ? flow.edges : [];

  // Refuse an oversized flow before doing any work that grows with its size.
  if (nodes.length > MAX_NODES) {
    return [`A flow can have at most ${MAX_NODES} nodes`];
  }
  if (edges.length > MAX_EDGES) {
    return [`A flow can have at most ${MAX_EDGES} edges`];
  }

  const ids = [];
  const seen = new Set();
  for (const node of nodes) {
    if (typeof node?.id !== "string" || !NODE_ID_RE.test(node.id)) {
      problems.push(
        `Invalid node id "${node?.id}": use a letter, then letters, digits or hyphens (up to 40)`,
      );
      continue;
    }
    if (seen.has(node.id)) problems.push(`Found a duplicate node id "${node.id}"`);
    seen.add(node.id);
    ids.push(node.id);
    if (!NODE_TYPE_NAMES.includes(node.type)) {
      problems.push(`Node "${node.id}" has an unknown node type "${node.type}"`);
    }
  }

  const triggers = nodes.filter((n) => n?.type === "trigger");
  if (triggers.length !== 1) {
    problems.push("A flow needs exactly one trigger");
  } else if (triggers[0].id !== "trigger") {
    problems.push('The trigger node must have the id "trigger"');
  }

  const nodeById = new Map(nodes.map((n) => [n?.id, n]));
  const perBranch = new Set();
  for (const edge of edges) {
    const from = nodeById.get(edge?.from);
    if (!from) {
      problems.push(`Edge starts at unknown node "${edge?.from}"`);
      continue;
    }
    if (!nodeById.has(edge?.to)) {
      problems.push(`Edge from "${edge.from}" goes to unknown node "${edge?.to}"`);
      continue;
    }
    if (from.type === "condition") {
      if (edge.branch !== "true" && edge.branch !== "false") {
        problems.push(`Edge from "${edge.from}": branch must be "true" or "false"`);
      }
    } else if (edge.branch !== undefined && edge.branch !== null) {
      problems.push(`Edge from "${edge.from}" must not have a branch`);
    }
    const key = `${edge.from}|${edge.branch ?? ""}`;
    if (perBranch.has(key)) {
      problems.push(`Node "${edge.from}" can have only one edge per branch`);
    }
    perBranch.add(key);
  }

  if (hasCycle(ids, edges)) problems.push("The flow contains a cycle");

  const incoming = incomingMap(edges);
  for (const node of nodes) {
    const config = node?.config ?? {};
    if (node?.type === "condition") {
      if (!CONDITION_OPERATORS.includes(config.operator)) {
        problems.push(`Condition "${node.id}": unknown operator "${config.operator}"`);
      }
      if (typeof config.value !== "string" || config.value.trim() === "") {
        problems.push(`Condition "${node.id}": the keyword cannot be empty`);
      }
    }
    if (node?.type === "action") {
      for (const key of ["connectionId", "skill"]) {
        if (typeof config[key] === "string" && config[key].includes("{{")) {
          const label = key === "connectionId" ? "connection" : "skill";
          problems.push(`Action "${node.id}": the ${label} must be chosen, not a reference`);
        }
      }
    }
    if (node?.type === "action" && forRun) {
      if (!config.connectionId) problems.push(`Action "${node.id}": choose a connection`);
      if (!config.skill) problems.push(`Action "${node.id}": choose a skill`);
    }

    const upstream = ancestorsOf(node?.id, incoming);
    for (const text of stringsIn(config)) {
      if (/\{\{|\}\}/.test(stripRefs(text))) {
        problems.push(
          `Node "${node.id}" has a malformed reference in "${text.slice(0, 60)}": write it as {{node.field}}`,
        );
      }
      for (const ref of findRefs(text)) {
        if (!nodeById.has(ref.node)) {
          problems.push(`Node "${node.id}" refers to unknown node "${ref.node}"`);
          continue;
        }
        if (!upstream.has(ref.node)) {
          problems.push(
            `Node "${node.id}" refers to "${ref.node}", which is not upstream (it runs later or not at all)`,
          );
          continue;
        }
        if (
          ref.node === "trigger" &&
          triggerFields &&
          !triggerFields.includes(ref.path.split(".")[0])
        ) {
          problems.push(
            `Node "${node.id}": trigger has no field "${ref.path}" (use ${triggerFields.join(", ")})`,
          );
        }
      }
    }
  }

  return problems;
}
