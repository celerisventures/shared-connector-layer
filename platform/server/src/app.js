import express from "express";
import cookieParser from "cookie-parser";
import mongoose from "mongoose";
import { createAuthRouter } from "./auth/routes.js";
import { requirePlatformHeader } from "./auth/session.js";
import { createConnectorClient } from "./connector/client.js";
import {
  createConnectorWebhookHandler,
  createEventsRouter,
} from "./events/routes.js";
import { createAdminRouter } from "./routes/admin.js";
import { createBlocksRouter } from "./routes/blocks.js";
import { createApiKeysRouter } from "./routes/apiKeys.js";
import { createActionsRouter } from "./routes/actions.js";
import { createConnectionsRouter } from "./routes/connections.js";
import { createFlowsRouter } from "./routes/flows.js";
import { createToolsRouter } from "./routes/tools.js";
import { ApiError, sendError } from "./respond.js";

function jsonParser(req, res, next) {
  const upload =
    req.method === "POST" &&
    /^\/api\/connections\/[^/]+\/actions\/drive\.upload$/.test(req.path);
  return express.json({ limit: upload ? "7mb" : "100kb" })(req, res, next);
}

export function createApp(config, { connectorClient } = {}) {
  const app = express();
  app.disable("x-powered-by");

  // Liveness for the container healthcheck and the deploy gate. Outside /api
  // so it needs no X-Requested-With header and no session. Unhealthy while
  // Mongo is not connected: without it every page is broken anyway.
  app.get("/healthz", (_req, res) => {
    const connected = mongoose.connection?.readyState === 1;
    res
      .status(connected ? 200 : 503)
      .json({ ok: connected, db: connected ? "up" : "down" });
  });

  const client =
    connectorClient ||
    createConnectorClient({
      baseUrl: config.connectorServiceUrl,
      secret: config.connectorProductSecret,
      timeoutMs: config.connectorTimeoutMs,
    });

  app.use((req, res, next) => {
    const origin = config.clientOrigin;
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Access-Control-Allow-Credentials", "true");
    res.setHeader(
      "Access-Control-Allow-Headers",
      "Content-Type, X-Requested-With, Idempotency-Key, Connector-Signature",
    );
    res.setHeader(
      "Access-Control-Allow-Methods",
      "GET,POST,PUT,PATCH,DELETE,OPTIONS",
    );
    if (req.method === "OPTIONS") {
      res.status(204).end();
      return;
    }
    next();
  });

  // Raw body BEFORE JSON parser — signature is over exact bytes.
  // No session cookie / X-Requested-With required.
  app.post(
    "/api/events/connector",
    express.raw({ type: () => true, limit: "1mb" }),
    createConnectorWebhookHandler(config),
  );

  app.use(jsonParser);
  app.use(cookieParser());
  app.use("/api", requirePlatformHeader);
  app.use("/api/auth", createAuthRouter(config));
  app.use("/api", createBlocksRouter(client));
  app.use("/api/admin", createAdminRouter(client));
  app.use("/api/api-keys", createApiKeysRouter());
  app.use("/api/tools", createToolsRouter(client));
  app.use("/api/connections", createConnectionsRouter(config, client));
  app.use("/api/connections", createActionsRouter(client));
  app.use("/api/events", createEventsRouter());
  app.use("/api", createFlowsRouter(config, client));

  app.use((req, _res, next) => {
    next(new ApiError("NOT_FOUND", "Not found", 404, false));
  });

  app.use((err, _req, res, _next) => {
    if (err?.type === "entity.too.large" || err?.status === 413) {
      sendError(
        res,
        new ApiError("INVALID_INPUT", "Request body too large", 400, false),
      );
      return;
    }
    sendError(res, err);
  });

  return app;
}
