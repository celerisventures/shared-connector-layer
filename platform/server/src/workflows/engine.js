import { performance } from "node:perf_hooks";
import { NODE_TYPES } from "./nodeTypes.js";
import { FlowError, resolveDeep } from "./refs.js";

function nextNodeId(flow, node, branch) {
  const edge = flow.edges.find(
    (e) => e.from === node.id && (e.branch ?? undefined) === (branch ?? undefined),
  );
  return edge ? edge.to : null;
}

/**
 * Walks a flow one node at a time. Every step is handed to `saveStep` (and
 * awaited) before the next node starts. Never throws for a step failure:
 * the failure is returned as `{ status: "failed", error }`.
 */
export async function runFlow({
  flow,
  runId,
  triggerData,
  runAction,
  describeAction,
  saveStep,
  maxSteps = 50,
}) {
  const byId = new Map(flow.nodes.map((n) => [n.id, n]));
  const state = {};
  let node = byId.get("trigger");
  let seq = 0;
  let result = null;

  while (node) {
    if (seq >= maxSteps) {
      return {
        status: "failed",
        result,
        error: {
          code: "STEP_LIMIT",
          message: `The flow stopped after ${maxSteps} steps`,
        },
      };
    }
    seq += 1;
    const started = performance.now();
    const nodeType = NODE_TYPES[node.type];
    let input = node.config;
    try {
      if (!nodeType) {
        throw new FlowError("INVALID_NODE", `Unknown node type "${node.type}"`);
      }
      input = resolveDeep(node.config ?? {}, state);
      const outcome = await nodeType.run(input, {
        triggerData,
        runAction,
        describeAction,
        runId,
        nodeId: node.id,
      });
      state[node.id] = outcome.output;
      if (node.type === "end") result = outcome.output.result;
      await saveStep({
        seq,
        nodeId: node.id,
        type: node.type,
        input,
        output: outcome.output,
        branch: outcome.branch ?? null,
        error: null,
        durationMs: Math.round(performance.now() - started),
      });
      node = byId.get(nextNodeId(flow, node, outcome.branch)) ?? null;
    } catch (err) {
      const error = {
        code: err?.code && typeof err.code === "string" ? err.code : "STEP_FAILED",
        message: String(err?.message ?? "The step failed"),
      };
      await saveStep({
        seq,
        nodeId: node.id,
        type: node.type,
        input,
        output: null,
        branch: null,
        error,
        durationMs: Math.round(performance.now() - started),
      });
      return { status: "failed", result, error };
    }
  }

  return { status: "done", result, error: null };
}
