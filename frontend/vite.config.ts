import { defineConfig } from "vite";

// During local development the frontend proxies API calls to the backend so the
// browser sees a single origin. In Docker the built assets are served by the
// backend itself, so relative URLs work without a proxy.
const backend = process.env.BACKEND_URL ?? "http://localhost:8000";

export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      "/api": backend,
      "/health": backend,
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
