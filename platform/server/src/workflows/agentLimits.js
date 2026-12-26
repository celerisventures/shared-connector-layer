/** The AI agent step's limits. No imports, so validate.js can use them without a cycle. */
export const AGENT_DEFAULTS = { maxTurns: 6 };
export const MAX_AGENT_TURNS = 10;
export const MAX_AGENT_TOOLS = 16;
export const MAX_OUTPUT_FIELDS = 10;
export const OUTPUT_FIELD_RE = /^[A-Za-z][A-Za-z0-9_]{0,39}$/;
/** Output keys the agent itself sets, so an answer field cannot take them. */
export const RESERVED_OUTPUTS = ["text", "toolCalls", "turns", "model", "usage"];
