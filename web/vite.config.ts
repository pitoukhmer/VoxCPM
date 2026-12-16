import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// API=http://localhost:8010 npm run dev   → site and studio against a running server
// API=http://localhost:8809 npm run dev   → then open /admin.html for the admin hub
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // SITE_ONLY=1 leaves the admin hub out. Docker images use it, because the hub never runs on a server.
  build: { rollupOptions: { input: process.env.SITE_ONLY ? ["index.html"] : ["index.html", "admin.html"] } },
  server: { proxy: { "/api": process.env.API ?? "http://localhost:8000" } },
});
