import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "/admin/",
  plugins: [react()],
  server: {
    port: 5006,
    proxy: { "/api": process.env.ADMIN_API_URL ?? "http://localhost:5007" },
  },
  // no inlined data: URIs, the CSP only allows files from this origin
  build: { assetsInlineLimit: 0, sourcemap: false, target: "es2022" },
});
