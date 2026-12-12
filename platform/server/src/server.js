import mongoose from "mongoose";
import { createApp } from "./app.js";
import { loadConfig } from "./config.js";

const config = loadConfig();
const app = createApp(config);

await mongoose.connect(config.mongodbUri);
const server = app.listen(config.port, "127.0.0.1", () => {
  console.log(`CelerisBridge server on http://127.0.0.1:${config.port}`);
});

async function shutdown() {
  server.close();
  await mongoose.disconnect();
  process.exit(0);
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
