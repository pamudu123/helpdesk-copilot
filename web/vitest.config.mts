import react from "@vitejs/plugin-react";
import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "."),
      "maplibre-gl": path.resolve(import.meta.dirname, "lib/stubs/maplibre-gl.ts"),
      "server-only": path.resolve(import.meta.dirname, "lib/stubs/server-only.ts"),
    },
  },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.{ts,tsx}"],
    // CopilotKit ships CSS imports; let Vite process the package instead of Node.
    server: { deps: { inline: [/@copilotkit\//] } },
  },
});
