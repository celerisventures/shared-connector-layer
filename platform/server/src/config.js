export function loadConfig(env = process.env) {
  return {
    port: Number(env.PORT || 5300),
    clientOrigin: env.CLIENT_ORIGIN || "http://localhost:5174",
    mongodbUri:
      env.MONGODB_URI || "mongodb://127.0.0.1:27017/connector_platform",
    connectorServiceUrl:
      env.CONNECTOR_SERVICE_URL || "http://127.0.0.1:5100",
    connectorProductSecret: env.CONNECTOR_PRODUCT_SECRET || "",
    connectorWebhookSecret: env.CONNECTOR_WEBHOOK_SECRET || "",
    nodeEnv: env.NODE_ENV || "development",
  };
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
