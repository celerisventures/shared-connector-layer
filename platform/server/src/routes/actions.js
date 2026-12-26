import { Router } from "express";
import { requireUser } from "../auth/session.js";
import { getOwned } from "../connector/ownership.js";
import { loadCatalog } from "../connector/catalog.js";
import { getAllowedAction } from "../connector/policy.js";
import {
  assertIdempotencyKey,
  pickAllowedFields,
  stripHtmlKeys,
} from "../connector/sanitize.js";
import { ApiError, sendOk } from "../respond.js";

export function createActionsRouter({ callService }) {
  const router = Router({ mergeParams: true });

  router.post(
    "/:id/actions/:action",
    requireUser,
    async (req, res, next) => {
      try {
        const { id, action } = req.params;
        const owned = await getOwned(req.user.id, id, callService);
        const catalog = await loadCatalog(callService);
        const allowed = getAllowedAction(catalog, owned.connector, action);
        if (!allowed) {
          throw new ApiError(
            "ACTION_NOT_ALLOWED",
            "Action not allowed",
            403,
            false,
          );
        }

        const idempotencyKey = assertIdempotencyKey(
          req.get("Idempotency-Key"),
          { required: allowed.writes },
        );

        const rawPayload = req.body?.payload;
        const body = pickAllowedFields(allowed.fields, rawPayload);

        // Never log contentBase64 or message bodies.
        const result = await callService(
          "POST",
          `/v1/connections/${id}/actions/${action}`,
          {
            body,
            idempotencyKey,
            write: allowed.writes,
          },
        );

        return sendOk(res, { result: stripHtmlKeys(result) });
      } catch (err) {
        next(err);
      }
    },
  );

  return router;
}
