import { Router } from "express";
import { requireUser } from "../auth/session.js";
import { mergeCatalogWithAllowList } from "../connector/policy.js";
import { sendOk } from "../respond.js";

export function createToolsRouter({ callService }) {
  const router = Router();

  router.get("/", requireUser, async (_req, res, next) => {
    try {
      const data = await callService("GET", "/v1/connectors");
      const merged = mergeCatalogWithAllowList(data.connectors || []);
      return sendOk(res, merged);
    } catch (err) {
      next(err);
    }
  });

  return router;
}
