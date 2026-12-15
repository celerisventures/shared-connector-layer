import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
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
});

