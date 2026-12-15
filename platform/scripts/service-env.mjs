#!/usr/bin/env node
/**
 * Safe edits/checks for VoiceLink connector_service .env.
 * Never prints secret values (except allow-listed keys on check).
 */

const PRINTABLE_VALUES = new Set([
  "ALLOWED_RETURN_URLS",
  "USE_FAKE_ADAPTERS",
  "PUBLIC_BASE_URL",
  "WEBHOOK_URL_PLATFORM",
]);

const CHECK_KEYS = [
  "PRODUCTS",
  "ALLOWED_RETURN_URLS",
  "USE_FAKE_ADAPTERS",
  "PUBLIC_BASE_URL",
  "WEBHOOK_URL_PLATFORM",
  "WEBHOOK_SECRET_PLATFORM",
];

const APPEND_KEYS = new Set(["PRODUCTS", "ALLOWED_RETURN_URLS"]);
const ADD_KEYS = new Set(["WEBHOOK_URL_PLATFORM", "WEBHOOK_SECRET_PLATFORM"]);
/** Non-secret public URL only — used to refresh the ngrok host. */
const SET_KEYS = new Set(["PUBLIC_BASE_URL"]);

export function usage() {
  return `Usage:
  node scripts/service-env.mjs --file <path> check
  node scripts/service-env.mjs --file <path> append PRODUCTS platform:<hash>
  node scripts/service-env.mjs --file <path> append ALLOWED_RETURN_URLS <url>
  node scripts/service-env.mjs --file <path> add WEBHOOK_URL_PLATFORM <url>
  node scripts/service-env.mjs --file <path> add WEBHOOK_SECRET_PLATFORM
  node scripts/service-env.mjs --file <path> set PUBLIC_BASE_URL <https-url>`;
}

export function parseArgs(argv) {
  const args = [...argv];
  let file = null;
  const i = args.indexOf("--file");
  if (i >= 0) {
    file = args[i + 1];
    args.splice(i, 2);
  }
  const [command, key, ...rest] = args;
  const value = rest.join(" ").trim();
  return { file, command, key, value };
}

function newlineOf(text) {
  return text.includes("\r\n") ? "\r\n" : "\n";
}

function splitLines(text) {
  const nl = newlineOf(text);
  const trailing = text.endsWith("\n") || text.endsWith("\r\n");
  const lines = text.length === 0 ? [] : text.split(/\r?\n/);
  if (lines.length && lines[lines.length - 1] === "") lines.pop();
  return { lines, nl, trailing };
}

function lineKey(line) {
  const m = /^([A-Za-z_][A-Za-z0-9_]*)=/.exec(line);
  return m ? m[1] : null;
}

function lineValue(line) {
  const idx = line.indexOf("=");
  return idx < 0 ? null : line.slice(idx + 1);
}

function findKeyIndex(lines, key) {
  return lines.findIndex((line) => lineKey(line) === key);
}

function getMap(lines) {
  const map = new Map();
  for (const line of lines) {
    const key = lineKey(line);
    if (key) map.set(key, lineValue(line) ?? "");
  }
  return map;
}

function check(lines) {
  const map = getMap(lines);
  const out = [];
  for (const key of CHECK_KEYS) {
    const raw = map.get(key);
    const state =
      raw === undefined || raw.length === 0 ? "empty" : "set";
    if (PRINTABLE_VALUES.has(key) && raw !== undefined) {
      out.push(`${key}=${state} value=${raw}`);
    } else {
      out.push(`${key}=${state}`);
    }
  }
  return `${out.join("\n")}\n`;
}

function appendCsv(existing, entry) {
  const parts = String(existing || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  if (!parts.includes(entry)) parts.push(entry);
  return parts.join(",");
}

function applyAppend(lines, key, value) {
  if (!APPEND_KEYS.has(key)) {
    throw new Error(`append not allowed for key: ${key}`);
  }
  if (!value) throw new Error("append requires a value");
  const idx = findKeyIndex(lines, key);
  if (idx < 0) {
    lines.push(`${key}=${value}`);
    return;
  }
  const current = lineValue(lines[idx]) ?? "";
  lines[idx] = `${key}=${appendCsv(current, value)}`;
}

function applyAdd(lines, key, value) {
  if (!ADD_KEYS.has(key)) {
    throw new Error(`add not allowed for key: ${key}`);
  }
  if (findKeyIndex(lines, key) >= 0) return;
  if (key === "WEBHOOK_SECRET_PLATFORM") {
    lines.push("WEBHOOK_SECRET_PLATFORM=");
    return;
  }
  if (!value) throw new Error("add requires a value");
  lines.push(`${key}=${value}`);
}

function applySet(lines, key, value) {
  if (!SET_KEYS.has(key)) {
    throw new Error(`set not allowed for key: ${key}`);
  }
  if (!value || !/^https:\/\//i.test(value)) {
    throw new Error("set PUBLIC_BASE_URL requires an https:// URL");
  }
  const normalized = value.replace(/\/+$/, "");
  const idx = findKeyIndex(lines, key);
  if (idx < 0) {
    lines.push(`${key}=${normalized}`);
    return;
  }
  lines[idx] = `${key}=${normalized}`;
}

function joinLines(lines, nl, trailing) {
  if (lines.length === 0) return trailing ? nl : "";
  return `${lines.join(nl)}${trailing || true ? nl : ""}`;
}

/**
 * @param {string[]} argv process argv without node/script
 * @param {{ read?: Function, write?: Function }} io
 */
export async function runServiceEnv(argv, io = {}) {
  const { file, command, key, value } = parseArgs(argv);
  if (!file || !command) throw new Error(usage());

  const read = io.read || (async (p) => {
    const fs = await import("node:fs/promises");
    return fs.readFile(p, "utf8");
  });
  const write = io.write || (async (p, c) => {
    const fs = await import("node:fs/promises");
    await fs.writeFile(p, c, "utf8");
  });

  const original = await read(file);
  const { lines, nl, trailing } = splitLines(original);

  if (command === "check") {
    return { stdout: check(lines), written: false };
  }

  if (command === "append") {
    applyAppend(lines, key, value);
  } else if (command === "add") {
    applyAdd(lines, key, value);
  } else if (command === "set") {
    applySet(lines, key, value);
  } else {
    throw new Error(`Unknown or refused command: ${command}`);
  }

  // Rebuild preserving newline style; only the edited/added key line changes.
  const editedLine = lines.find((l) => lineKey(l) === key);
  const { lines: origLines } = splitLines(original);
  let seen = false;
  const outLines = origLines.map((line) => {
    if (lineKey(line) === key) {
      seen = true;
      return editedLine;
    }
    return line;
  });
  if (!seen && editedLine) outLines.push(editedLine);

  await write(file, joinLines(outLines, nl, trailing || outLines.length > 0));
  return { stdout: "", written: true };
}

async function main() {
  try {
    const result = await runServiceEnv(process.argv.slice(2));
    if (result.stdout) process.stdout.write(result.stdout);
  } catch (err) {
    process.stderr.write(`${err.message || err}\n`);
    process.exitCode = 1;
  }
}

const entry = process.argv[1] || "";
if (entry.endsWith("service-env.mjs") || entry.endsWith("service-env.js")) {
  main();
}
