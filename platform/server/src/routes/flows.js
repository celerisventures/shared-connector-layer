import { Router } from "express";
import mongoose from "mongoose";
import { requireUser } from "../auth/session.js";
import { getOwned } from "../connector/ownership.js";
import { ALLOWED_ACTIONS, getAllowedAction } from "../connector/policy.js";
import { pickAllowedFields, stripHtmlKeys } from "../connector/sanitize.js";
import { Flow } from "../models/Flow.js";
import { Run } from "../models/Run.js";
import { RunStep } from "../models/RunStep.js";
import { ApiError, sendOk } from "../respond.js";
import { runFlow } from "../workflows/engine.js";
import { NODE_TYPES } from "../workflows/nodeTypes.js";
import { TEMPLATES } from "../workflows/templates.js";
import { validateFlow } from "../workflows/validate.js";

const notFound = () => new ApiError("NOT_FOUND", "Not found", 404, false);
const invalid = (message) => new ApiError("INVALID_INPUT", message, 400, false);

function plainFlow(doc) {
  return {
    id: String(doc._id),
    name: doc.name,
    nodes: doc.nodes ?? [],
    edges: doc.edges ?? [],
    createdAt: doc.createdAt?.toISOString?.() ?? null,
    updatedAt: doc.updatedAt?.toISOString?.() ?? null,
  };
}

function plainRun(doc) {
  return {
    id: String(doc._id),
    flowId: String(doc.flowId),
    status: doc.status,
    triggerData: doc.triggerData,
    result: doc.result ?? null,
    error: doc.error ?? null,
    startedAt: doc.startedAt?.toISOString?.() ?? null,
    finishedAt: doc.finishedAt?.toISOString?.() ?? null,
  };
}

function plainStep(doc) {
  return {
    seq: doc.seq,
    nodeId: doc.nodeId,
    type: doc.type,
    input: doc.input,
    output: doc.output,
    branch: doc.branch ?? null,
    error: doc.error ?? null,
    durationMs: doc.durationMs,
  };
}

/** Only the fields we store, whatever else the browser sent. */
function cleanFlowBody(body) {
  const name =
    typeof body?.name === "string" && body.name.trim()
      ? body.name.trim().slice(0, 100)
      : "Untitled workflow";
  if (!Array.isArray(body?.nodes) || !Array.isArray(body?.edges)) {
    throw invalid("nodes and edges must be lists");
  }
  const nodes = body.nodes.map((n) => ({
    id: n?.id,
    type: n?.type,
    name: typeof n?.name === "string" ? n.name.slice(0, 100) : undefined,
    config: n?.config && typeof n.config === "object" ? n.config : {},
    position:
      n?.position && Number.isFinite(n.position.x) && Number.isFinite(n.position.y)
        ? { x: n.position.x, y: n.position.y }
        : undefined,
  }));
  const edges = body.edges.map((e) => ({
    from: e?.from,
    to: e?.to,
    ...(e?.branch ? { branch: e.branch } : {}),
  }));
  return { name, nodes, edges };
}

function assertValid(flow, opts) {
  const problems = validateFlow(flow, opts);
  if (problems.length) throw invalid(problems.join("; "));
}

function coerce(field, value) {
  if (value === undefined) return value;
  if (field.type === "list") {
    return String(value)
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }
  if (field.type === "number") return Number(value);
  if (field.type === "boolean") return String(value) === "true";
  return String(value);
}

/** The engine's way to call a skill: same checks as the Connected Apps action route. */
function makeRunAction(userId, callService) {
  return async function runAction({ connectionId, skill, payload, idempotencyKey }) {
    const owned = await getOwned(userId, connectionId, callService);
    const allowed = getAllowedAction(owned.connector, skill);
    if (!allowed) {
      throw new ApiError("ACTION_NOT_ALLOWED", "Action not allowed", 403, false);
    }
    const typed = {};
    for (const field of allowed.fields) {
      if (Object.prototype.hasOwnProperty.call(payload ?? {}, field.name)) {
        typed[field.name] = coerce(field, payload[field.name]);
      }
    }
    const body = pickAllowedFields(allowed.fields, typed);
    const result = await callService(
      "POST",
      `/v1/connections/${owned.id}/actions/${skill}`,
      { body, idempotencyKey: allowed.writes ? idempotencyKey : undefined, write: allowed.writes },
    );
    return stripHtmlKeys(result);
  };
}

/** True when a write skill in this flow would go through a real (non-fake) connection. */
async function wouldSendForReal(userId, flow, callService) {
  const connectors = new Set();
  for (const node of flow.nodes) {
    if (node.type !== "action") continue;
    try {
      const owned = await getOwned(userId, node.config.connectionId, callService);
      if (getAllowedAction(owned.connector, node.config.skill)?.writes) {
        connectors.add(owned.connector);
      }
    } catch (err) {
      // A connection that is not there or not ours fails its own step later.
      // Anything else (the service is down) means we cannot tell, so we do not run.
      if (err?.code !== "NOT_FOUND" && err?.code !== "INVALID_INPUT") throw err;
    }
  }
  if (connectors.size === 0) return false;
  const catalog = await callService("GET", "/v1/connectors");
  const list = Array.isArray(catalog.connectors) ? catalog.connectors : [];
  return [...connectors].some((id) => list.find((c) => c.id === id)?.auth !== "fake");
}

function validTriggerData(data) {
  const out = {};
  for (const key of ["from", "subject", "body", "messageId"]) {
    if (typeof data?.[key] !== "string" || data[key].trim() === "") {
      throw invalid(`triggerData.${key} is required`);
    }
    out[key] = data[key];
  }
  return out;
}

export function createFlowsRouter(_config, { callService }) {
  const router = Router();

  async function ownedFlow(req) {
    if (!mongoose.isValidObjectId(req.params.id)) throw notFound();
    const doc = await Flow.findOne({ _id: req.params.id, ownerUserId: req.user.id });
    if (!doc) throw notFound();
    return doc;
  }

  router.get("/node-types", requireUser, (_req, res) => {
    sendOk(res, {
      nodeTypes: Object.values(NODE_TYPES).map(({ type, label, configSchema }) => ({
        type,
        label,
        configSchema,
      })),
      actions: ALLOWED_ACTIONS,
    });
  });

  router.get("/flow-templates", requireUser, (_req, res) => {
    sendOk(res, { templates: TEMPLATES.map(({ id, name }) => ({ id, name })) });
  });

  router.get("/flows", requireUser, async (req, res, next) => {
    try {
      const docs = await Flow.find({ ownerUserId: req.user.id }).sort({ updatedAt: -1 });
      sendOk(res, {
        flows: docs.map((d) => ({
          id: String(d._id),
          name: d.name,
          updatedAt: d.updatedAt?.toISOString?.() ?? null,
        })),
      });
    } catch (err) {
      next(err);
    }
  });

  router.post("/flows", requireUser, async (req, res, next) => {
    try {
      let data;
      if (req.body?.templateId !== undefined) {
        const template = TEMPLATES.find((t) => t.id === req.body.templateId);
        if (!template) throw invalid("Unknown template");
        data = {
          name: template.name,
          nodes: structuredClone(template.flow.nodes),
          edges: structuredClone(template.flow.edges),
        };
      } else {
        data = cleanFlowBody(req.body);
      }
      assertValid(data);
      const doc = await Flow.create({ ...data, ownerUserId: req.user.id });
      sendOk(res, { flow: plainFlow(doc) }, 201);
    } catch (err) {
      next(err);
    }
  });

  router.get("/flows/:id", requireUser, async (req, res, next) => {
    try {
      sendOk(res, { flow: plainFlow(await ownedFlow(req)) });
    } catch (err) {
      next(err);
    }
  });

  router.put("/flows/:id", requireUser, async (req, res, next) => {
    try {
      const doc = await ownedFlow(req);
      const data = cleanFlowBody(req.body);
      assertValid(data);
      doc.name = data.name;
      doc.nodes = data.nodes;
      doc.edges = data.edges;
      doc.markModified("nodes");
      doc.markModified("edges");
      await doc.save();
      sendOk(res, { flow: plainFlow(doc) });
    } catch (err) {
      next(err);
    }
  });

  router.delete("/flows/:id", requireUser, async (req, res, next) => {
    try {
      const doc = await ownedFlow(req);
      const runs = await Run.find({ flowId: doc._id }).select("_id");
      await RunStep.deleteMany({ runId: { $in: runs.map((r) => r._id) } });
      await Run.deleteMany({ flowId: doc._id });
      await doc.deleteOne();
      sendOk(res, { deleted: true });
    } catch (err) {
      next(err);
    }
  });

  router.post("/flows/:id/runs", requireUser, async (req, res, next) => {
    try {
      const doc = await ownedFlow(req);
      const flow = plainFlow(doc);
      const triggerData = validTriggerData(req.body?.triggerData);
      assertValid(flow, { forRun: true });

      if (
        req.body?.confirmRealSend !== true &&
        (await wouldSendForReal(req.user.id, flow, callService))
      ) {
        throw new ApiError(
          "CONFIRMATION_REQUIRED",
          "This flow would send through a real account. Confirm to continue.",
          409,
          false,
        );
      }

      const run = await Run.create({
        flowId: doc._id,
        ownerUserId: req.user.id,
        status: "running",
        triggerData,
      });
      const outcome = await runFlow({
        flow,
        runId: String(run._id),
        triggerData,
        runAction: makeRunAction(req.user.id, callService),
        saveStep: (step) => RunStep.create({ ...step, runId: run._id }),
      });
      run.status = outcome.status;
      run.result = outcome.result;
      run.error = outcome.error;
      run.finishedAt = new Date();
      await run.save();

      const steps = await RunStep.find({ runId: run._id }).sort({ seq: 1 });
      sendOk(res, { run: plainRun(run), steps: steps.map(plainStep) });
    } catch (err) {
      next(err);
    }
  });

  router.get("/runs/:id", requireUser, async (req, res, next) => {
    try {
      if (!mongoose.isValidObjectId(req.params.id)) throw notFound();
      const run = await Run.findOne({ _id: req.params.id, ownerUserId: req.user.id });
      if (!run) throw notFound();
      const steps = await RunStep.find({ runId: run._id }).sort({ seq: 1 });
      sendOk(res, { run: plainRun(run), steps: steps.map(plainStep) });
    } catch (err) {
      next(err);
    }
  });

  return router;
}
