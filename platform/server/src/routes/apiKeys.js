import { createHash, randomBytes } from "node:crypto";
import { Router } from "express";
import { requireUser } from "../auth/session.js";
import { ApiKey } from "../models/ApiKey.js";
import { ApiError, sendOk } from "../respond.js";

const PRODUCT_ID_RE = /^[a-z][a-z0-9_-]{0,63}$/;

function publicKey(doc) {
  return {
    id: String(doc._id),
    name: doc.name,
    productId: doc.productId,
    keyPrefix: doc.keyPrefix,
    createdAt: doc.createdAt,
    createdBy: doc.createdBy,
  };
}

export function createApiKeysRouter() {
  const router = Router();
  router.use(requireUser);

  router.get("/", async (_req, res, next) => {
    try {
      const rows = await ApiKey.find({}).sort({ createdAt: -1 }).limit(200);
      sendOk(res, { keys: rows.map(publicKey) });
    } catch (err) {
      next(err);
    }
  });

  router.post("/", async (req, res, next) => {
    try {
      const name =
        typeof req.body?.name === "string" ? req.body.name.trim() : "";
      const productId =
        typeof req.body?.productId === "string"
          ? req.body.productId.trim().toLowerCase()
          : "";
      if (!name || name.length > 120) {
        throw new ApiError("INVALID_INPUT", "name is required", 400, false);
      }
      if (!PRODUCT_ID_RE.test(productId)) {
        throw new ApiError(
          "INVALID_INPUT",
          "productId must be a lowercase id",
          400,
          false,
        );
      }

      const secret = randomBytes(32).toString("base64url");
      const secretHash = createHash("sha256").update(secret).digest("hex");
      const keyPrefix = secret.slice(0, 8);

      const doc = await ApiKey.create({
        name,
        productId,
        keyPrefix,
        secretHash,
        createdBy: req.user.id,
      });

      sendOk(
        res,
        {
          key: publicKey(doc),
          secret,
          hash: secretHash,
          productsEntry: `${productId}:${secretHash}`,
        },
        201,
      );
    } catch (err) {
      next(err);
    }
  });

  router.delete("/:id", async (req, res, next) => {
    try {
      const id = req.params.id;
      if (!id || !/^[a-f0-9]{24}$/i.test(id)) {
        throw new ApiError("INVALID_INPUT", "Invalid key id", 400, false);
      }
      const deleted = await ApiKey.findByIdAndDelete(id);
      if (!deleted) {
        throw new ApiError("NOT_FOUND", "API key not found", 404, false);
      }
      sendOk(res, { id: String(deleted._id), deleted: true });
    } catch (err) {
      next(err);
    }
  });

  return router;
}
