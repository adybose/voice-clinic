/// <reference types="vitest/config" />
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// Settings come from the repo-root .env (CLINIC_API_BASE_URL); nothing is hard-coded here.
const repoRoot = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, repoRoot, "");
  const apiTarget = env.CLINIC_API_BASE_URL;
  if (mode === "development" && !apiTarget) {
    console.warn("CLINIC_API_BASE_URL is not set in the root .env: /api requests will fail.");
  }
  return {
    plugins: [
      react(),
      VitePWA({
        registerType: "autoUpdate",
        includeAssets: ["icon.svg"],
        manifest: {
          name: "Voice Clinic — Doctor",
          short_name: "Clinic",
          description: "Today's patients, the hands-free interpreter and prescriptions.",
          display: "standalone",
          start_url: "/",
          background_color: "#0f3d3e",
          theme_color: "#0f3d3e",
          icons: [{ src: "icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any maskable" }],
        },
      }),
    ],
    server: {
      port: 5173,
      strictPort: true,
      // The tablet reaches the dev server through a Cloudflare quick tunnel (HTTPS for the mic).
      allowedHosts: [".trycloudflare.com"],
      proxy: apiTarget ? { "/api": { target: apiTarget, changeOrigin: true } } : undefined,
    },
    test: {
      environment: "jsdom",
      setupFiles: ["src/test/setup.ts"],
    },
  };
});
