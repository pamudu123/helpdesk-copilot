import { getBearer } from "@/lib/auth/session";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

// Demo controls: take a mock source down / up. ADMIN_TOKEN stays on the server.
const SERVERS = new Set(["servicenow", "jira", "sharepoint", "history"]);

export async function GET() {
  if (!(await getBearer())) return jsonError(401, "unauthenticated", "Sign in again.");
  return relay(await sourcesFetch("/admin/state", { admin: true }), "Sources service");
}

export async function POST(req: Request) {
  if (!(await getBearer())) return jsonError(401, "unauthenticated", "Sign in again.");
  const body = await req.json().catch(() => null);
  const down = body?.down;
  if (!down || typeof down !== "object") return jsonError(400, "bad_request", "Body must be {down: {...}}");
  const clean: Record<string, boolean> = {};
  for (const [k, v] of Object.entries(down)) {
    if (SERVERS.has(k) && typeof v === "boolean") clean[k] = v;
  }
  return relay(
    await sourcesFetch("/admin/state", {
      method: "POST",
      admin: true,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ down: clean }),
    }),
    "Sources service",
  );
}
