export class FlowError extends Error {
  constructor(code, message) {
    super(message);
    this.name = "FlowError";
    this.code = code;
  }
}

export const NODE_ID_RE = /^[A-Za-z][A-Za-z0-9-]{0,39}$/;

const REF_SOURCE = "\\{\\{\\s*([A-Za-z][A-Za-z0-9-]*)\\.([A-Za-z0-9_.]+)\\s*\\}\\}";

/** Every `{{node.path}}` in a template, in order. */
export function findRefs(template) {
  const out = [];
  for (const match of String(template).matchAll(new RegExp(REF_SOURCE, "g"))) {
    out.push({ node: match[1], path: match[2] });
  }
  return out;
}

/** The template with every valid `{{node.path}}` removed (what is left must not hold `{{` or `}}`). */
export function stripRefs(template) {
  return String(template).replace(new RegExp(REF_SOURCE, "g"), "");
}

function lookup(state, node, path) {
  if (!state || !Object.prototype.hasOwnProperty.call(state, node)) {
    throw new FlowError(
      "UNRESOLVED_REFERENCE",
      `Reference {{${node}.${path}}}: no node "${node}" has run yet`,
    );
  }
  let value = state[node];
  for (const part of path.split(".")) {
    if (
      value === null ||
      typeof value !== "object" ||
      !Object.prototype.hasOwnProperty.call(value, part)
    ) {
      throw new FlowError(
        "UNRESOLVED_REFERENCE",
        `Reference {{${node}.${path}}}: "${node}" has no field "${path}"`,
      );
    }
    value = value[part];
  }
  return value;
}

/**
 * Replace each `{{node.path}}` with its value. One pass only, so text that
 * came from a reference (for example an email body) is never expanded again.
 */
export function resolveTemplate(template, state) {
  return String(template).replace(new RegExp(REF_SOURCE, "g"), (_m, node, path) => {
    const value = lookup(state, node, path);
    return typeof value === "string" ? value : JSON.stringify(value);
  });
}

/** `resolveTemplate` on every string inside plain objects and arrays. */
export function resolveDeep(value, state) {
  if (typeof value === "string") return resolveTemplate(value, state);
  if (Array.isArray(value)) return value.map((v) => resolveDeep(v, state));
  if (value && typeof value === "object") {
    const out = {};
    for (const [key, child] of Object.entries(value)) {
      out[key] = resolveDeep(child, state);
    }
    return out;
  }
  return value;
}
