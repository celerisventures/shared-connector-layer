import { runAgent } from "./agent.js";
import { FlowError } from "./refs.js";
import { TRIGGER_SOURCE_NAMES } from "./triggers.js";
import { CONDITION_OPERATORS, NODE_TYPE_NAMES } from "./validate.js";

/**
 * One module per node type. `configSchema` generates the form in the canvas.
 * `run` receives the node's config with every `{{…}}` already resolved.
 */
function evaluate(operator, haystack, needle) {
  const a = String(haystack).trim().toLowerCase();
  const b = String(needle).trim().toLowerCase();
  if (operator === "contains") return a.includes(b);
  if (operator === "not contains") return !a.includes(b);
  if (operator === "equals") return a === b;
  throw new FlowError("INVALID_NODE", `Unknown operator "${operator}"`);
}

export const NODE_TYPES = {
  trigger: {
    type: "trigger",
    label: "Trigger: new email",
    configSchema: {
      fields: [
        {
          name: "source",
          type: "select",
          options: TRIGGER_SOURCE_NAMES,
          required: true,
        },
      ],
    },
    async run(_config, ctx) {
      return { status: "done", output: ctx.triggerData };
    },
  },

  condition: {
    type: "condition",
    label: "Condition (keyword)",
    configSchema: {
      fields: [
        { name: "field", type: "text", required: true },
        {
          name: "operator",
          type: "select",
          options: CONDITION_OPERATORS,
          required: true,
        },
        { name: "value", type: "text", required: true },
      ],
    },
    async run(config) {
      const matched = evaluate(config.operator, config.field, config.value);
      return {
        status: "done",
        output: { matched },
        branch: matched ? "true" : "false",
      };
    },
  },

  action: {
    type: "action",
    label: "Action",
    configSchema: {
      fields: [
        { name: "connectionId", type: "text", required: true },
        { name: "skill", type: "text", required: true },
        { name: "fields", type: "fields" },
      ],
    },
    async run(config, ctx) {
      const output = await ctx.runAction({
        connectionId: config.connectionId,
        skill: config.skill,
        payload: config.fields ?? {},
        idempotencyKey: `${ctx.runId}-${ctx.nodeId}`,
      });
      return { status: "done", output };
    },
  },

  agent: {
    type: "agent",
    label: "AI agent",
    configSchema: {
      fields: [
        { name: "connectionId", type: "text", required: true },
        { name: "model", type: "text", required: true },
        { name: "system", type: "longtext" },
        { name: "prompt", type: "longtext", required: true },
        { name: "tools", type: "tools" },
        { name: "outputFields", type: "list" },
        { name: "maxTurns", type: "number" },
        { name: "temperature", type: "number" },
      ],
    },
    async run(config, ctx) {
      return { status: "done", output: await runAgent(config, ctx) };
    },
  },

  end: {
    type: "end",
    label: "End",
    configSchema: { fields: [{ name: "result", type: "longtext" }] },
    async run(config) {
      return { status: "done", output: { result: config.result ?? "" } };
    },
  },
};

// Keep the registry and the validator's list of names in step.
for (const name of NODE_TYPE_NAMES) {
  if (!NODE_TYPES[name]) throw new Error(`Missing node type module: ${name}`);
}
