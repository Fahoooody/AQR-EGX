import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Built files are served by `egxlab app` from web/dist. The dev server proxies /api to a running `egxlab app`
// (port 8765); write requests from the dev server are refused by design (origin check), so test writes on the built app.
export default defineConfig({
  plugins: [react()],
  base: "/",
  build: { outDir: "dist", assetsDir: "assets", sourcemap: false, chunkSizeWarningLimit: 900 },
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy: { "/api": "http://127.0.0.1:8765" } },
  test: { environment: "node", include: ["src/**/*.test.ts", "src/**/*.test.tsx"] },   // .tsx tests opt into jsdom per file
});
