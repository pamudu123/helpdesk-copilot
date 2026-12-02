import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Lets a second dev server run from the same folder (e.g. NEXT_DIST_DIR=.next-alt on port 3001).
  ...(process.env.NEXT_DIST_DIR ? { distDir: process.env.NEXT_DIST_DIR } : {}),
  // Classic dynamic rendering: every page reads the session cookie per request.
  turbopack: {
    // Optional CopilotKit peer used only by the standard Map component, which we omit.
    resolveAlias: { "maplibre-gl": "./lib/stubs/maplibre-gl.ts" },
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
