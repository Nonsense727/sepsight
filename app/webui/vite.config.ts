import path from "node:path";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

// The edge gateway (app/edge/server.py) serves dist/ at "/" and the API at /api.
// `npm run dev` proxies the API to a gateway running on :8000.
const GATEWAY = process.env.SEPSIGHT_GATEWAY ?? "http://127.0.0.1:8000";

export default defineConfig({
  base: "./", // relative asset paths: works at "/" on the gateway and under a sub-path on GitHub Pages
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  server: {
    port: 5173,
    proxy: { "/api": { target: GATEWAY, changeOrigin: true }, "/cloud-config.js": GATEWAY },
  },
  build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 900 },
});
