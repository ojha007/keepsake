import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { mockApi } from "./dev/mock-api.js";

// Running the web app locally (see docs/development.md):
//   make dev        sample data built in (dev/mock-api.js): no AWS, no sign-in
//   make dev-live   your deployed Keepsake behind a local proxy (/api and /media), using your session from the
//                   deployed site (KEEPSAKE_SESSION), because signing in always returns to the deployed address
const live = (process.env.KEEPSAKE_API || "").replace(/\/+$/, "");
const session = process.env.KEEPSAKE_SESSION || "";

function addSession(proxy) {
  proxy.on("proxyReq", (req) => {
    if (!session) return;
    const cookies = [req.getHeader("cookie"), `__Host-keepsake=${session}`].filter(Boolean).join("; ");
    req.setHeader("cookie", cookies);
  });
}

export default defineConfig({
  plugins: [vue(), ...(process.env.KEEPSAKE_MOCK ? [mockApi()] : [])],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } }, // import "@/lib/api.js"
  build: { target: "es2022", sourcemap: false },
  server: {
    port: 5173,
    strictPort: true,
    // Docker on a Mac doesn't always pass file-change events into the container
    watch: process.env.KEEPSAKE_POLL ? { usePolling: true, interval: 300 } : undefined,
    proxy: live ? {
      "/api": { target: live, changeOrigin: true, configure: addSession },
      "/media": { target: live, changeOrigin: true },
    } : undefined,
  },
  test: { environment: "jsdom" },
});
