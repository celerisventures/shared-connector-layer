import { NODE_ID_RE, findRefs } from "./refs.js";

export const NODE_TYPE_NAMES = ["trigger", "condition", "action", "end"];
export const TRIGGER_FIELDS = ["from", "subject", "body", "messageId"];
export const CONDITION_OPERATORS = ["contains", "not contains", "equals"];
const MAX_NODES = 50;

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

function ancestorsOf(id, edges) {
  const seen = new Set();
  const stack = [id];
  while (stack.length) {
    const cur = stack.pop();
    for (const e of edges) {
      if (e.to === cur && !seen.has(e.from)) {
        seen.add(e.from);
        stack.push(e.from);
      }
    }
  }
  return seen;
}

/** Problems with a flow, as readable messages. `[]` means valid. */
export function validateFlow(flow, { forRun = false } = {}) {
  const problems = [];
  const nodes = Array.isArray(flow?.nodes) ? flow.nodes : [];
  const edges = Array.isArray(flow?.edges) ? flow.edges : [];

  if (nodes.length > MAX_NODES) {
    problems.push(`A flow can have at most ${MAX_NODES} nodes`);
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
    if (node?.type === "action" && forRun) {
      if (!config.connectionId) problems.push(`Action "${node.id}": choose a connection`);
      if (!config.skill) problems.push(`Action "${node.id}": choose a skill`);
    }

    const upstream = ancestorsOf(node?.id, edges);
    for (const text of stringsIn(config)) {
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
        if (ref.node === "trigger" && !TRIGGER_FIELDS.includes(ref.path.split(".")[0])) {
          problems.push(
            `Node "${node.id}": trigger has no field "${ref.path}" (use ${TRIGGER_FIELDS.join(", ")})`,
          );
        }
      }
    }
  }

  return problems;
}
