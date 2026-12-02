import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Built files are served by `egxlab app` from web/dist. The dev server proxies /api to a running `egxlab app`
// (port 8765); write requests from the dev server are refused by design (origin check), so test writes on the built app.
export default defineConfig({
  plugins: [react()],
  base: "/",
  // Perspective loads its own WASM and worker: it must not be pre-bundled in dev.
  optimizeDeps: { exclude: ["@finos/perspective", "@finos/perspective-viewer"] },
  resolve: { alias: { "@/": "/src/" } },   // shadcn-style imports; tsconfig "paths" holds the same mapping
  build: {
    outDir: "dist",
    assetsDir: "assets",
    sourcemap: false,
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/react/") || id.includes("node_modules/react-dom/") || id.includes("node_modules\\react\\") || id.includes("node_modules\\react-dom\\")) {
            return "vendor-react";
          }
          if (id.includes("node_modules/@tanstack/react-query") || id.includes("node_modules\\@tanstack\\react-query")) {
            return "vendor-query";
          }
          if (id.includes("node_modules/zod") || id.includes("node_modules\\zod")) {
            return "vendor-zod";
          }
          return undefined;
        },
      },
    },
  },
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy: { "/api": "http://127.0.0.1:8765" } },
  // Heavy full-App jsdom tests are CPU-contended with more workers (measured; see usability.test.tsx FULL_APP_TIMEOUT_MS).
  test: { maxWorkers: "50%", environment: "node", include: ["src/**/*.test.ts", "src/**/*.test.tsx"] },   // .tsx tests opt into jsdom per file
});
