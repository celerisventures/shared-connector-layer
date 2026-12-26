import { Router } from "express";
import { requireUser } from "../auth/session.js";
import { loadCatalog } from "../connector/catalog.js";
import { mergeCatalogWithAllowList } from "../connector/policy.js";
import { sendOk } from "../respond.js";

export function createToolsRouter({ callService }) {
  const router = Router();

  router.get("/", requireUser, async (_req, res, next) => {
    try {
      const catalog = await loadCatalog(callService);
      return sendOk(res, mergeCatalogWithAllowList(catalog));
    } catch (err) {
      next(err);
    }
  });

  return router;
}
