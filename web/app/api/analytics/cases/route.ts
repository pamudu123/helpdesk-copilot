import { getBearer } from "@/lib/auth/session";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

// Drill-down from a chart click: the exact cases behind one category (CONTRACTS §8, §11).
// The user's bearer is added server-side; the sources service applies the user's access.
export async function POST(req: Request) {
  const bearer = await getBearer();
  if (!bearer) return jsonError(401, "unauthenticated", "Sign in again.");
  const body = await req.json().catch(() => null);
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return jsonError(400, "bad_request", "expected {filters, cursor?, limit?}");
  }
  const { filters, cursor, limit, sort } = body as Record<string, unknown>;
  const res = await sourcesFetch("/analytics/cases", {
    method: "POST",
    bearer,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filters: filters ?? {}, cursor: cursor ?? null, limit: limit ?? 25, sort }),
  });
  return relay(res, "Sources service");
}
