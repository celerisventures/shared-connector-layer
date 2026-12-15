import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The production build is served under https://<connector host>/app/ (the
// connector service keeps /v1 and /health on the same vhost), so assets and
// router paths need that prefix. Dev stays at the root on port 5174.
// Override with VITE_BASE_PATH if it ever moves.
export default defineConfig(({ mode }) => ({
  base: process.env.VITE_BASE_PATH || (mode === "production" ? "/app/" : "/"),
  plugins: [react()],
  server: {
    port: 5174,
    strictPort: true,
    proxy: {
      // Use "/api/" so SPA routes like /api-keys are not proxied to Express.
      "/api/": {
        target: "http://127.0.0.1:5300",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.js"],
    env: {
      VITE_SAMPLE_DATA: "true",
    },
  },
}));
