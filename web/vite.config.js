import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// `npm run dev` proxies /api to a deployed Keepsake so you can work on the UI locally:
//   KEEPSAKE_API=https://dxxxx.cloudfront.net npm run dev
export default defineConfig({
  plugins: [vue()],
  build: { target: "es2022", sourcemap: false },
  server: {
    proxy: process.env.KEEPSAKE_API ? { "/api": { target: process.env.KEEPSAKE_API, changeOrigin: true } } : undefined,
  },
  test: { environment: "jsdom" },
});
