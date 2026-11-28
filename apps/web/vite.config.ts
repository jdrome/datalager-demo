import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// In Docker the API is reachable at http://api:8000; on your own machine at localhost.
const apiUrl = process.env.API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // Windows + Docker does not send file-change events, so poll for edits.
    watch: { usePolling: true, interval: 300 },
    // The browser only ever talks to this server; /api is forwarded to the API.
    // That keeps the sign-in cookie on one origin and avoids CORS.
    proxy: { "/api": { target: apiUrl, changeOrigin: true } },
  },
  // Unit tests: npm test
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    clearMocks: true,
    restoreMocks: true,
  },
});
