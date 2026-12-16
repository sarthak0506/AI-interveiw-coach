import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The browser calls the API at /api on the same origin as the page, and the dev
// server passes it on to the backend. That way one URL (localhost, or a public
// demo tunnel) serves both the app and the API.
const apiTarget = `http://127.0.0.1:${process.env.API_PORT || 8001}`;

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    // Hostnames of free demo tunnels (Cloudflare quick tunnels, ngrok).
    allowedHosts: [".trycloudflare.com", ".ngrok-free.app", ".ngrok-free.dev", ".ngrok.app"],
    proxy: {
      "/api": {
        target: apiTarget,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
