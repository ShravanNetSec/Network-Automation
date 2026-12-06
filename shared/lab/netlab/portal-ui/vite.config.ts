import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `npm run dev` serves the UI on :5173 and proxies the API to a running `netlab portal`.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../netlab/portal/static",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500,
  },
  server: {
    proxy: { "/api": { target: "http://127.0.0.1:8080", ws: true, changeOrigin: true } },
  },
});
