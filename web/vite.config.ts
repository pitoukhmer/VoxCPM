import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// API=http://localhost:8010 npm run dev   → site and studio against a running server
// API=http://localhost:8809 npm run dev   → then open /admin.html for the admin hub
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { rollupOptions: { input: ["index.html", "admin.html"] } },
  server: { proxy: { "/api": process.env.API ?? "http://localhost:8000" } },
});
