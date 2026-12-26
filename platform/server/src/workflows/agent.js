/**
 * The AI agent step: a language model that may use the flow owner's apps.
 *
 * The Connector Service runs one model turn at a time (`chat.complete`).
 * This loop sends the conversation, runs each tool the model asks for
 * through the same `runAction` an action step uses (so ownership and the
 * allow list apply), and sends the results back, until the model answers
 * or runs out of turns.
 *
 * Tools are only the app operations the person ticked on the node. Anything
 * the agent reads (an email, say) can try to talk it into using them, so a
 * write tool should be ticked only when the agent is meant to use it.
 */
import { FlowError } from "./refs.js";
import { OPERATION_DEFAULTS, PROVIDER_DEFAULTS, humanizeSkill } from "./providers.js";

import {
  AGENT_DEFAULTS,
  MAX_AGENT_TURNS,
  OUTPUT_FIELD_RE,
} from "./agentLimits.js";

export * from "./agentLimits.js";
const FINAL = "final_answer";
const MAX_CALLS_PER_TURN = 8;
const MAX_RESULT_CHARS = 16_000;

/** A catalog field as JSON Schema, in the small subset every provider takes. */
function schemaOf(field) {
  const base = (() => {
    switch (field.type) {
      case "number":
        return { type: "number" };
      case "boolean":
        return { type: "boolean" };
      case "list":
        return { type: "array", items: { type: field.of?.type === "object" ? "object" : "string" } };
      case "object":
        return { type: "object" };
      default:
        return { type: "string" };
    }
  })();
  const notes = [field.note, field.type === "datetime" ? "ISO 8601 date and time" : null].filter(Boolean);
  return notes.length ? { ...base, description: notes.join(". ") } : base;
}

function toolName(connector, skill, taken) {
  const base = `${connector}_${skill}`.replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 60);
  let name = base;
  for (let n = 2; taken.has(name); n += 1) name = `${base}_${n}`;
  taken.add(name);
  return name;
}

/**
 * The tools offered to the model, from the node's ticked operations.
 * `describeAction` checks each one is the owner's and allowed.
 */
export async function buildTools(picked, describeAction, outputFields) {
  const taken = new Set([FINAL]);
  const tools = [];
  for (const { connectionId, skill } of picked ?? []) {
    const described = await describeAction({ connectionId, skill });
    const app = PROVIDER_DEFAULTS[described.connector]?.label ?? described.connector;
    const op = OPERATION_DEFAULTS[skill];
    const account = described.accountLabel ? ` (${described.accountLabel})` : "";
    const properties = {};
    const required = [];
    for (const field of described.fields ?? []) {
      properties[field.name] = schemaOf(field);
      if (field.required) required.push(field.name);
    }
    tools.push({
      name: toolName(described.connector, skill, taken),
      label: `${app}: ${op?.label ?? humanizeSkill(skill)}`,
      connectionId,
      skill,
      definition: {
        description:
          `${app}${account}: ${op?.label ?? humanizeSkill(skill)}. ${op?.description ?? ""}`.trim() +
          (described.writes ? " This changes data: it sends, creates or updates." : " Read only."),
        parameters: { type: "object", properties, ...(required.length ? { required } : {}) },
      },
    });
  }
  const definitions = tools.map((t) => ({ name: t.name, ...t.definition }));
  if (outputFields.length) {
    definitions.push({
      name: FINAL,
      description: "Give your final answer. Call this once, when you are done, and only then.",
      parameters: {
        type: "object",
        properties: Object.fromEntries(outputFields.map((f) => [f, { type: "string" }])),
        required: outputFields,
      },
    });
  }
  return { tools, definitions };
}

function cleanList(value) {
  return Array.isArray(value) ? value : [];
}

function numberOr(value, fallback) {
  if (value === "" || value === null || value === undefined) return fallback;
  const n = Number(value);
  return Number.isFinite(n) ? n : fallback;
}

function asText(value) {
  const text = typeof value === "string" ? value : JSON.stringify(value ?? null);
  return text.length > MAX_RESULT_CHARS ? `${text.slice(0, MAX_RESULT_CHARS)}… [cut]` : text;
}

/** The answer fields from a JSON object in plain text, when the model wrote one instead of calling the tool. */
function fieldsFromText(text, outputFields) {
  const match = String(text ?? "").match(/\{[\s\S]*\}/);
  if (!match) return null;
  try {
    const parsed = JSON.parse(match[0]);
    if (!parsed || typeof parsed !== "object") return null;
    if (!outputFields.every((f) => f in parsed)) return null;
    return Object.fromEntries(outputFields.map((f) => [f, asText(parsed[f]).replace(/^"|"$/g, "")]));
  } catch {
    return null;
  }
}

export async function runAgent(config, ctx) {
  const outputFields = cleanList(config.outputFields).filter((f) => OUTPUT_FIELD_RE.test(f));
  const maxTurns = Math.min(MAX_AGENT_TURNS, Math.max(1, Math.trunc(numberOr(config.maxTurns, AGENT_DEFAULTS.maxTurns))));
  const { tools, definitions } = await buildTools(cleanList(config.tools), ctx.describeAction, outputFields);
  const byName = new Map(tools.map((t) => [t.name, t]));

  const system = [
    String(config.system ?? "").trim(),
    outputFields.length ? `When you are done, call ${FINAL} with: ${outputFields.join(", ")}.` : "",
  ]
    .filter(Boolean)
    .join("\n\n");
  const messages = [{ role: "user", text: String(config.prompt ?? "") }];
  const toolCalls = [];
  const usage = { inputTokens: 0, outputTokens: 0 };
  let model = config.model;

  for (let turn = 1; turn <= maxTurns; turn += 1) {
    const reply = await ctx.runAction({
      connectionId: config.connectionId,
      skill: "chat.complete",
      payload: {
        model: config.model,
        // A copy: the conversation keeps growing after this turn is sent.
        messages: [...messages],
        ...(system ? { system } : {}),
        ...(definitions.length ? { tools: definitions } : {}),
        ...(numberOr(config.maxTokens, null) ? { maxTokens: numberOr(config.maxTokens, null) } : {}),
        ...(numberOr(config.temperature, null) !== null ? { temperature: numberOr(config.temperature, null) } : {}),
      },
    });
    usage.inputTokens += Number(reply?.usage?.input_tokens ?? 0);
    usage.outputTokens += Number(reply?.usage?.output_tokens ?? 0);
    model = reply?.model || model;
    const text = typeof reply?.text === "string" ? reply.text : "";
    const calls = cleanList(reply?.tool_calls).slice(0, MAX_CALLS_PER_TURN);
    messages.push({
      role: "assistant",
      text,
      toolCalls: calls.map((c) => ({ id: c.id, name: c.name, input: c.input ?? {}, signature: c.signature ?? null })),
    });
    const done = (fields) => ({
      text,
      ...fields,
      toolCalls,
      turns: turn,
      model,
      usage,
    });

    const final = calls.find((c) => c.name === FINAL);
    if (final && outputFields.length) {
      const input = final.input ?? {};
      return done(Object.fromEntries(outputFields.map((f) => [f, input[f] == null ? "" : asText(input[f]).replace(/^"|"$/g, "")])));
    }
    if (!calls.length) {
      if (!outputFields.length) return done({});
      const parsed = fieldsFromText(text, outputFields);
      if (parsed) return done(parsed);
      throw new FlowError("AGENT_NO_ANSWER", `The model answered without giving ${outputFields.join(", ")}`);
    }

    for (const [index, call] of calls.entries()) {
      const tool = byName.get(call.name);
      let content;
      let isError = false;
      if (!tool) {
        content = `There is no tool called "${call.name}".`;
        isError = true;
      } else {
        try {
          const output = await ctx.runAction({
            connectionId: tool.connectionId,
            skill: tool.skill,
            payload: call.input ?? {},
            idempotencyKey: `${ctx.runId}-${ctx.nodeId}-${turn}-${index}`,
          });
          content = asText(output);
          toolCalls.push({ tool: tool.label, skill: tool.skill, input: call.input ?? {}, ok: true, output });
        } catch (err) {
          content = `Failed: ${err?.message ?? "the tool failed"}`;
          isError = true;
          toolCalls.push({
            tool: tool.label,
            skill: tool.skill,
            input: call.input ?? {},
            ok: false,
            error: { code: err?.code ?? "STEP_FAILED", message: String(err?.message ?? "") },
          });
        }
      }
      messages.push({ role: "tool", toolCallId: call.id, name: call.name, content, isError });
    }
  }
  throw new FlowError("AGENT_TURN_LIMIT", `The agent did not finish within ${maxTurns} turns`);
}
