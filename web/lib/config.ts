import "server-only";

// Server-only configuration. Local defaults from CONTRACTS.md §3 apply only when running
// locally; on any Vercel deployment every variable must be set explicitly.
const isDeployed = Boolean(process.env.VERCEL_ENV);

function read(name: string, devDefault: string): string {
  const v = process.env[name];
  if (v && v.length > 0) return v;
  if (isDeployed) throw new Error(`${name} is not set`);
  return devDefault;
}

export const config = {
  get agentUrl() {
    return read("AGENT_URL", "http://127.0.0.1:8000").replace(/\/+$/, "");
  },
  get sourcesUrl() {
    return read("SOURCES_URL", "http://127.0.0.1:8100").replace(/\/+$/, "");
  },
  get jwtSecret() {
    return read("JWT_SECRET", "dev-secret-change-me-at-least-32-characters-long");
  },
  get adminToken() {
    return read("ADMIN_TOKEN", "dev-admin-token");
  },
};
