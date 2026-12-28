import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5000,
    // same origin as in production, so auth cookies behave identically
    proxy: { "/api": process.env.API_URL ?? "http://localhost:5001" },
  },
  // no inlined data: URIs, the CSP only allows files from this origin
  build: { assetsInlineLimit: 0, sourcemap: false, target: "es2022" },
});
