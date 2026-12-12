import { Router } from "express";
import { requireUser } from "../auth/session.js";
import { ConnectionOwner } from "../models/ConnectionOwner.js";
import { Event } from "../models/Event.js";
import { User } from "../models/User.js";
import { stripHtmlKeys } from "../connector/sanitize.js";
import { sendOk } from "../respond.js";
import { verifySignature } from "./verify.js";


async function resolveOwnerUserId({ reference, connectionId }) {
  if (reference) {
    try {
      const user = await User.findById(String(reference));
      if (user) return String(user._id);
    } catch {
      /* invalid ObjectId */
    }
  }
  if (connectionId) {
    const row = await ConnectionOwner.findOne({ connectionId }).lean();
    if (row) return String(row.userId);
  }
  return null;
}

export function createConnectorWebhookHandler(config) {
  return async function connectorWebhook(req, res) {
    const raw = req.body; // Buffer from express.raw
    const header = req.get("Connector-Signature");
    if (
      !verifySignature(
        config.connectorWebhookSecret,
        raw,
        header,
      )
    ) {
      res.status(401).end();
      return;
    }

    let payload;
    try {
      payload = JSON.parse(Buffer.isBuffer(raw) ? raw.toString("utf8") : String(raw));
    } catch {
      res.status(401).end();
      return;
    }

    const {
      id,
      type,
      createdAt,
      connectionId,
      connector,
      reference,
      data,
    } = payload || {};

    if (!id || !type || !connectionId || !connector) {
      res.status(204).end();
      return;
    }

    const userId = await resolveOwnerUserId({ reference, connectionId });
    if (!userId) {
      res.status(204).end();
      return;
    }

    const cleanData = stripHtmlKeys(data ?? {});
    try {
      await Event.create({
        id: String(id),
        type: String(type),
        connector: String(connector),
        connectionId: String(connectionId),
        userId,
        createdAt: createdAt ? new Date(createdAt) : new Date(),
        data: cleanData,
      });
    } catch (err) {
      // Duplicate id (unique index) — treat as success (idempotent)
      if (err?.code === 11000) {
        res.status(204).end();
        return;
      }
      console.error("Failed to store connector event");
      res.status(204).end();
      return;
    }

    res.status(204).end();
  };
}

export function createEventsRouter() {
  const router = Router();

  router.get("/", requireUser, async (req, res, next) => {
    try {
      let limit = Number(req.query.limit);
      if (!Number.isFinite(limit) || limit < 1) limit = 20;
      limit = Math.min(Math.trunc(limit), 100);

      const filter = { userId: req.user.id };
      if (req.query.before) {
        const before = new Date(String(req.query.before));
        if (!Number.isNaN(before.getTime())) {
          filter.createdAt = { $lt: before };
        }
      }

      const rows = await Event.find(filter)
        .sort({ createdAt: -1 })
        .limit(limit)
        .lean();

      const events = rows.map((e) => ({
        id: e.id,
        type: e.type,
        connector: e.connector,
        connectionId: e.connectionId,
        createdAt: e.createdAt.toISOString(),
        data: e.data,
      }));

      const nextBefore =
        events.length === limit ? events[events.length - 1].createdAt : null;

      return sendOk(res, { events, nextBefore });
    } catch (err) {
      next(err);
    }
  });

  return router;
}
