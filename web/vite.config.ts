import react from "@vitejs/plugin-react";
import type { ProxyOptions } from "vite";
import { defineConfig } from "vitest/config";

// Where the Kaban server listens; the dev and preview servers forward /api to it.
const target = `http://127.0.0.1:${process.env["KABAN_PORT"] ?? "4180"}`;

// The policy the Kaban server sends with every file it serves (add-web-app-serving).
const contentSecurityPolicy = [
  "default-src 'self'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'none'",
].join("; ");

// No changeOrigin: the browser's Host and Origin pass through unchanged. When the Kaban server dies
// in the middle of a response (the live stream), the browser's connection is torn down too: the
// proxy would otherwise keep it open and the page would go on showing "Live" with nothing arriving.
const proxy: Record<string, ProxyOptions> = {
  "/api": {
    target,
    configure: (server) => {
      server.on("proxyRes", (upstream, _request, response) => {
        upstream.on("close", () => {
          if (!upstream.complete) response.destroy();
        });
      });
    },
  },
};

export default defineConfig({
  plugins: [react()],
  base: "/",
  build: { assetsInlineLimit: 0 },
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    strictPort: true,
    proxy,
    headers: {
      "Content-Security-Policy": contentSecurityPolicy,
      "X-Content-Type-Options": "nosniff",
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["./src/test/setup.ts"],
  },
});
