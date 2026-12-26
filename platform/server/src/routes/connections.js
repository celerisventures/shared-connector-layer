import { Router } from "express";
import { requireUser } from "../auth/session.js";
import {
  assertConnectionId,
  getOwned,
  listOwned,
  recordFakeOwnership,
} from "../connector/ownership.js";
import { loadCatalog } from "../connector/catalog.js";
import { ENABLED_ACTIONS } from "../connector/policy.js";
import { ApiError, sendOk } from "../respond.js";

export function createConnectionsRouter(config, { callService }) {
  const router = Router();

  router.get("/", requireUser, async (req, res, next) => {
    try {
      const connections = await listOwned(req.user.id, callService);
      return sendOk(res, { connections });
    } catch (err) {
      next(err);
    }
  });

  router.post("/session", requireUser, async (req, res, next) => {
    try {
      const connector = req.body?.connector;
      if (typeof connector !== "string" || !connector) {
        throw new ApiError("INVALID_INPUT", "connector is required", 400, false);
      }
      if (!ENABLED_ACTIONS[connector]) {
        throw new ApiError("NOT_FOUND", "Unknown connector", 404, false);
      }

      // Ignore any reference or returnUrl from the browser.
      const catalog = await loadCatalog(callService);
      const meta = catalog.connectors.get(connector);
      if (!meta) {
        throw new ApiError("NOT_FOUND", "Unknown connector", 404, false);
      }

      if (meta.auth === "fake") {
        const created = await callService("POST", "/v1/connections/fake", {
          body: { connector },
        });
        await recordFakeOwnership(created.id, req.user.id);
        return sendOk(res, {
          connection: {
            id: created.id,
            connector: created.connector,
            status: created.status,
            accountLabel:
              created.account_label ?? created.accountLabel ?? null,
            createdAt: created.created_at ?? created.createdAt ?? null,
          },
        });
      }

      // A language model connects with the user's own API key. The key goes
      // straight to the Connector Service, which checks and encrypts it; it
      // is never stored or logged here.
      if (meta.auth === "key") {
        const apiKey = req.body?.apiKey;
        if (typeof apiKey !== "string" || !apiKey.trim()) {
          throw new ApiError("INVALID_INPUT", "apiKey is required", 400, false);
        }
        const created = await callService("POST", "/v1/connections/key", {
          body: { connector, apiKey, reference: String(req.user.id) },
        });
        return sendOk(res, {
          connection: {
            id: created.id,
            connector: created.connector,
            status: created.status,
            accountLabel: created.account_label ?? created.accountLabel ?? null,
            createdAt: created.created_at ?? created.createdAt ?? null,
          },
        });
      }

      const body = {
        connector,
        reference: req.user.id,
        returnUrl: `${config.clientBaseUrl ?? config.clientOrigin}/connected`,
      };
      const { phone, siteUrl } = req.body;
      // A bridge login pairs a phone instead of redirecting the browser.
      if (meta.auth === "bridge") {
        if (typeof phone !== "string" || !phone.trim()) {
          throw new ApiError("INVALID_INPUT", "phone is required", 400, false);
        }
        body.phone = phone.trim();
      }
      if (connector === "jira" && typeof siteUrl === "string" && siteUrl) {
        body.siteUrl = siteUrl;
      }

      const data = await callService("POST", "/v1/connections/session", { body });
      if (meta.auth === "bridge") {
        return sendOk(res, {
          connectionId: data.connectionId,
          pairingCode: data.pairingCode,
        });
      }
      return sendOk(res, { connectUrl: data.connectUrl });
    } catch (err) {
      next(err);
    }
  });

  router.delete("/:id", requireUser, async (req, res, next) => {
    try {
      const id = assertConnectionId(req.params.id);
      await getOwned(req.user.id, id, callService);
      const data = await callService("DELETE", `/v1/connections/${id}`);
      return sendOk(res, { revoked: data.revoked ?? null });
    } catch (err) {
      next(err);
    }
  });

  return router;
}
