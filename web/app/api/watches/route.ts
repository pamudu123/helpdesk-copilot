import { getBearer } from "@/lib/auth/session";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

// Watched Jira issues (CONTRACTS §8b). The user's bearer is added server-side.
const KEY = /^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$/;

export async function GET() {
  const bearer = await getBearer();
  if (!bearer) return jsonError(401, "unauthenticated", "Sign in again.");
  return relay(await sourcesFetch("/watches", { bearer }), "Sources service");
}

export async function POST(req: Request) {
  const bearer = await getBearer();
  if (!bearer) return jsonError(401, "unauthenticated", "Sign in again.");
  const body = await req.json().catch(() => null);
  const key = typeof body?.issue_key === "string" ? body.issue_key.trim() : "";
  if (!KEY.test(key)) return jsonError(400, "bad_request", "issue_key must look like PORT-4821");
  return relay(
    await sourcesFetch("/watches", {
      method: "POST",
      bearer,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ issue_key: key.toUpperCase() }),
    }),
    "Sources service",
  );
}
