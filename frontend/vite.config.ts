import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The browser talks to /api/*; Vite forwards to the FastAPI service (no CORS needed in dev).
const API = process.env.VITE_API_URL ?? "http://localhost:8100";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": { target: API, rewrite: (p) => p.replace(/^\/api/, "") } } },
});
