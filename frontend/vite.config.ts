import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development, API calls are proxied to the PipelineGuard API on :8300.
const proxy = {
  "/api": "http://localhost:8300",
  "/health": "http://localhost:8300",
  "/openapi.json": "http://localhost:8300",
  "/docs": "http://localhost:8300",
};

export default defineConfig({
  plugins: [react()],
  preview: { port: 5176, proxy },
  server: {
    port: 5176,
    proxy: {
      "/api": "http://localhost:8300",
      "/health": "http://localhost:8300",
      "/openapi.json": "http://localhost:8300",
      "/docs": "http://localhost:8300",
    },
  },
});
