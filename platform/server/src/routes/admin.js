import { Router } from "express";
import { requireUser } from "../auth/session.js";
import { sendOk } from "../respond.js";

/**
 * Proxies Connector Service /v1/admin/* with the platform product secret.
 */
export function createAdminRouter(client) {
  const router = Router();
  router.use(requireUser);

  async function proxyGet(path, res, next) {
    try {
      const data = await client.callService("GET", path);
      sendOk(res, data);
    } catch (err) {
      next(err);
    }
  }

  router.get("/usage", (req, res, next) =>
    proxyGet("/v1/admin/usage", res, next),
  );
  router.get("/products", (req, res, next) =>
    proxyGet("/v1/admin/products", res, next),
  );
  router.get("/integrations", (req, res, next) =>
    proxyGet("/v1/admin/integrations", res, next),
  );
  router.get("/variables", (req, res, next) =>
    proxyGet("/v1/admin/variables", res, next),
  );

  return router;
}
