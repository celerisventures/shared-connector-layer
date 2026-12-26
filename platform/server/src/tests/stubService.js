import http from "node:http";
import { CATALOG_FIXTURE } from "./catalogFixture.js";

/**
 * In-process Connector Service stub with the service envelope.
 * Records requests for assertions.
 */
export function startStubService({
  handlers = {},
  hangWrites = false,
  hangMs = 60_000,
} = {}) {
  const requests = [];

  const server = http.createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const raw = Buffer.concat(chunks);
    const url = new URL(req.url || "/", "http://127.0.0.1");
    const entry = {
      method: req.method,
      path: url.pathname,
      headers: { ...req.headers },
      body: raw.length ? raw.toString("utf8") : "",
    };
    try {
      entry.json = entry.body ? JSON.parse(entry.body) : undefined;
    } catch {
      entry.json = undefined;
    }
    requests.push(entry);

    const key = `${req.method} ${url.pathname}`;
    // Bridge reads the catalog to know what an action takes, so most routes
    // need one. It comes before "*", which is there for the action routes:
    // a test that means to answer the catalog gives its exact key.
    const catalogDefault =
      key === "GET /v1/connectors" ? () => ({ payload: { ok: true, data: CATALOG_FIXTURE } }) : null;
    const handler = handlers[key] || catalogDefault || handlers["*"];

    if (hangWrites && req.method === "POST" && url.pathname.includes("/actions/")) {
      // Delay long enough for a short client timeout, then finish so the server can close.
      await new Promise((r) => setTimeout(r, Math.min(hangMs, 500)));
      const body = JSON.stringify({ ok: true, data: { late: true } });
      res.writeHead(200, {
        "Content-Type": "application/json",
        "Content-Length": Buffer.byteLength(body),
      });
      res.end(body);
      return;
    }

    let status = 200;
    let payload = { ok: true, data: {} };
    if (typeof handler === "function") {
      const result = await handler(entry, req, res);
      if (result?.__raw) {
        res.writeHead(result.status || 200, result.headers || {
          "Content-Type": "text/plain",
        });
        res.end(result.body ?? "");
        return;
      }
      status = result?.status || 200;
      payload = result?.payload ?? payload;
    }

    const body = JSON.stringify(payload);
    res.writeHead(status, {
      "Content-Type": "application/json",
      "Content-Length": Buffer.byteLength(body),
    });
    res.end(body);
  });

  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      resolve({
        port,
        baseUrl: `http://127.0.0.1:${port}`,
        requests,
        async close() {
          if (typeof server.closeAllConnections === "function") {
            server.closeAllConnections();
          }
          await new Promise((r, j) => server.close((err) => (err ? j(err) : r())));
        },
      });
    });
  });
}
