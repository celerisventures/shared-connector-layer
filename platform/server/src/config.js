export function loadConfig(env = process.env) {
  const clientOrigin = env.CLIENT_ORIGIN || "http://localhost:5174";
  return {
    port: Number(env.PORT || 5300),
    // 127.0.0.1 on a bare host; 0.0.0.0 inside the container, where compose
    // publishes the port on the droplet's loopback only.
    bindHost: env.BIND_HOST || "127.0.0.1",
    clientOrigin,
    // Where the browser has the UI: the origin plus any path prefix, e.g.
    // https://connector.celerisone.com/app. Used to build OAuth return URLs,
    // which the connector service matches against ALLOWED_RETURN_URLS exactly.
    clientBaseUrl: stripTrailingSlash(env.CLIENT_BASE_URL || clientOrigin),
    mongodbUri:
      env.MONGODB_URI || "mongodb://127.0.0.1:27017/connector_platform",
    connectorServiceUrl:
      env.CONNECTOR_SERVICE_URL || "http://127.0.0.1:5100",
    connectorProductSecret: env.CONNECTOR_PRODUCT_SECRET || "",
    connectorWebhookSecret: env.CONNECTOR_WEBHOOK_SECRET || "",
    nodeEnv: env.NODE_ENV || "development",
  };
}

export function stripTrailingSlash(value) {
  return String(value).replace(/\/+$/, "");
}

export function assertTestDatabase(uri) {
  const name = databaseNameFromUri(uri);
  if (!name.endsWith("_test")) {
    throw new Error(
      `Refusing to run tests against database "${name}" (must end with _test)`,
    );
  }
  return name;
}

export function databaseNameFromUri(uri) {
  const withoutQuery = String(uri).split("?")[0];
  const parts = withoutQuery.split("/");
  return parts[parts.length - 1] || "";
}
