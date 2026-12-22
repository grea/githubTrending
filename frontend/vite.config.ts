import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

const backendPort = process.env.BACKEND_PORT || "18000";
const apiProxy = {
  "/api": {
    target: `http://127.0.0.1:${backendPort}`,
    changeOrigin: true,
  },
};

export default defineConfig({
  plugins: [react()],
  server: {
    port: 15173,
    proxy: apiProxy,
  },
  preview: {
    port: 14173,
    proxy: apiProxy,
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/testSetup.ts",
  },
});
