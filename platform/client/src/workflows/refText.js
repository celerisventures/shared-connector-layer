/**
 * `{{step.field}}` references inside text: finding them, naming them in
 * words, and checking them against what earlier steps hand on.
 */
import { valueAt } from "./graph.js";

// Same shape the server accepts (platform/server/src/workflows/refs.js).
const REF = /\{\{\s*([A-Za-z][A-Za-z0-9-]*)\.([A-Za-z0-9_.]+)\s*\}\}/g;

/** Text → segments: plain text, and references with where they sit. */
export function tokenize(text) {
  const value = String(text ?? "");
  const out = [];
  let last = 0;
  for (const match of value.matchAll(REF)) {
    if (match.index > last) out.push({ text: value.slice(last, match.index) });
    out.push({
      text: match[0],
      ref: { node: match[1], path: match[2], raw: match[0] },
      start: match.index,
      end: match.index + match[0].length,
    });
    last = match.index + match[0].length;
  }
  if (last < value.length) out.push({ text: value.slice(last) });
  return out;
}

/** The reference the caret is inside or right after, if any. */
export function refAt(text, position) {
  return tokenize(text).find((s) => s.ref && position > s.start && position < s.end) ?? null;
}

/** The reference that ends exactly at `position` (for Backspace). */
export function refEndingAt(text, position) {
  return tokenize(text).find((s) => s.ref && s.end === position) ?? null;
}

/** An unfinished `{{...` just before the caret: what has been typed after it. */
export function openRefBefore(text, position) {
  const before = String(text ?? "").slice(0, position);
  const match = before.match(/\{\{\s*([A-Za-z0-9_.-]*)$/);
  return match ? { start: before.length - match[0].length, query: match[1] } : null;
}

function words(path) {
  return path
    .split(".")
    .map((part) => (/^\d+$/.test(part) ? (part === "0" ? "first item" : `item ${Number(part) + 1}`) : part));
}

/**
 * Every reference earlier steps offer, flattened from the input panel's
 * trees: `{ ref, node, path, label, type, value, leaf }`.
 */
export function flattenSources(sources = []) {
  const out = [];
  for (const source of sources) {
    const walk = (fields) => {
      for (const field of fields ?? []) {
        out.push({
          ref: `{{${source.nodeId}.${field.path}}}`,
          node: source.nodeId,
          path: field.path,
          label: [source.name, ...words(field.path)].join(" › "),
          type: field.type,
          value: source.output ? valueAt(source.output, field.path) : undefined,
          // Leaves with no described inside (e.g. toolCalls) may go deeper.
          open: !field.children?.length && ["list", "object", "any"].includes(field.type),
        });
        walk(field.children);
      }
    };
    walk(source.fields);
  }
  return out;
}

/**
 * What one reference means here: its words, value, and whether it works.
 * `status` is "ok", "unknown-step" (not before this one) or "unknown-field".
 */
export function describeRef(ref, options, sources = []) {
  const exact = options.find((o) => o.node === ref.node && o.path === ref.path);
  if (exact) return { ...exact, status: "ok" };
  const source = sources.find((s) => s.nodeId === ref.node);
  if (!source) {
    return { label: `${ref.node} › ${words(ref.path).join(" › ")}`, status: "unknown-step" };
  }
  const label = [source.name, ...words(ref.path)].join(" › ");
  const deeper = options.find((o) => o.node === ref.node && o.open && ref.path.startsWith(`${o.path}.`));
  if (deeper) {
    return {
      label,
      status: "ok",
      value: source.output ? valueAt(source.output, ref.path) : undefined,
    };
  }
  // Nothing describes this step's output yet (e.g. no action chosen): trust it.
  if (!source.fields?.length) return { label, status: "ok" };
  return { label, status: "unknown-field" };
}

/** Short text for a value from the last run. */
export function previewValue(value, max = 60) {
  if (value === undefined) return null;
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}
