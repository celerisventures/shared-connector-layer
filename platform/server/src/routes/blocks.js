import { Router } from "express";
import { requireRole, requireUser } from "../auth/session.js";
import { loadCatalog } from "../connector/catalog.js";
import { NodeDefinition } from "../models/NodeDefinition.js";
import { ProviderSetting } from "../models/ProviderSetting.js";
import { ApiError, sendOk } from "../respond.js";
import {
  builtinDefaults,
  cleanBlock,
  COLOR_NAMES,
  CREATABLE_EXECUTORS,
  ensureBuiltinBlocks,
  ICON_NAMES,
  listBlocks,
  plainBlock,
} from "../workflows/blocks.js";
import {
  cleanProvider,
  ensureProviderSettings,
  listProviders,
  providerDefaults,
} from "../workflows/providers.js";

const notFound = () => new ApiError("NOT_FOUND", "Block not found", 404, false);
const invalid = (message) => new ApiError("INVALID_INPUT", message, 400, false);

/**
 * Workflow blocks. Everyone signed in can read them (the editor needs them);
 * only a super admin can change them.
 */
export function createBlocksRouter({ callService }) {
  const router = Router();
  const admin = [requireUser, requireRole("super_admin")];

  async function catalogOrNull() {
    try {
      return await loadCatalog(callService);
    } catch {
      return null; // checked for shape only; names are checked when the catalog is back
    }
  }

  async function findBlock(key) {
    await ensureBuiltinBlocks();
    const doc = await NodeDefinition.findOne({ key });
    if (!doc) throw notFound();
    return doc;
  }

  router.get("/blocks", requireUser, async (_req, res, next) => {
    try {
      const catalog = await catalogOrNull();
      sendOk(res, {
        blocks: await listBlocks(),
        // Apps and their operations; empty while the catalog is unreachable.
        providers: catalog ? await listProviders(catalog) : [],
        icons: ICON_NAMES,
        colors: COLOR_NAMES,
        executors: CREATABLE_EXECUTORS,
      });
    } catch (err) {
      next(err);
    }
  });

  router.post("/admin/blocks", ...admin, async (req, res, next) => {
    try {
      await ensureBuiltinBlocks();
      const { problems, block } = cleanBlock(req.body, { catalog: await catalogOrNull() });
      if (problems.length) throw invalid(problems.join("; "));
      if (await NodeDefinition.exists({ key: block.key })) {
        throw new ApiError("CONFLICT", `A block with key "${block.key}" already exists`, 409, false);
      }
      const doc = await NodeDefinition.create({ ...block, builtin: false });
      sendOk(res, { block: plainBlock(doc) }, 201);
    } catch (err) {
      next(err);
    }
  });

  router.put("/admin/blocks/:key", ...admin, async (req, res, next) => {
    try {
      const doc = await findBlock(req.params.key);
      const { problems, block } = cleanBlock(req.body, {
        existing: plainBlock(doc),
        catalog: await catalogOrNull(),
      });
      if (problems.length) throw invalid(problems.join("; "));
      doc.set(block);
      await doc.save();
      sendOk(res, { block: plainBlock(doc) });
    } catch (err) {
      next(err);
    }
  });

  router.post("/admin/blocks/:key/reset", ...admin, async (req, res, next) => {
    try {
      const doc = await findBlock(req.params.key);
      const defaults = builtinDefaults(doc.key);
      if (!defaults) throw invalid("Only a built-in block can be reset");
      doc.set(defaults);
      await doc.save();
      sendOk(res, { block: plainBlock(doc) });
    } catch (err) {
      next(err);
    }
  });

  // Flows that use a deleted block keep their own config and still run.
  router.delete("/admin/blocks/:key", ...admin, async (req, res, next) => {
    try {
      const doc = await findBlock(req.params.key);
      if (doc.builtin) throw invalid("A built-in block cannot be deleted; disable it instead");
      await doc.deleteOne();
      sendOk(res, { deleted: true });
    } catch (err) {
      next(err);
    }
  });

  // ----- Apps (providers) and their operations -----

  async function findProvider(connector) {
    await ensureProviderSettings();
    return ProviderSetting.findOne({ connector });
  }

  router.put("/admin/providers/:id", ...admin, async (req, res, next) => {
    try {
      const catalog = await catalogOrNull();
      const { problems, setting } = cleanProvider(req.params.id, req.body, { catalog });
      if (problems.length) throw invalid(problems.join("; "));
      const doc = (await findProvider(req.params.id)) ?? new ProviderSetting({ connector: req.params.id });
      doc.set(setting);
      await doc.save();
      const list = catalog ? await listProviders(catalog) : [];
      sendOk(res, { provider: list.find((p) => p.id === req.params.id) ?? null });
    } catch (err) {
      next(err);
    }
  });

  router.post("/admin/providers/:id/reset", ...admin, async (req, res, next) => {
    try {
      const doc = await findProvider(req.params.id);
      if (!doc) throw notFound();
      doc.set(providerDefaults(req.params.id));
      await doc.save();
      const catalog = await catalogOrNull();
      const list = catalog ? await listProviders(catalog) : [];
      sendOk(res, { provider: list.find((p) => p.id === req.params.id) ?? null });
    } catch (err) {
      next(err);
    }
  });

  return router;
}
