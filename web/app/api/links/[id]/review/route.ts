import { getBearer } from "@/lib/auth/session";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

// Confirm / reject a cross-system link. Adds the user's bearer server-side (CONTRACTS §8).
export async function POST(req: Request, ctx: { params: Promise<{ id: string }> }) {
  const bearer = await getBearer();
  if (!bearer) return jsonError(401, "unauthenticated", "Sign in again.");
  const { id } = await ctx.params;
  if (!/^\d+$/.test(id)) return jsonError(400, "bad_request", "Invalid link id");
  const body = await req.json().catch(() => null);
  const decision = body?.decision;
  if (decision !== "confirmed" && decision !== "rejected") {
    return jsonError(400, "bad_request", "decision must be 'confirmed' or 'rejected'");
  }
  const res = await sourcesFetch(`/links/${id}/review`, {
    method: "POST",
    bearer,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision }),
  });
  return relay(res, "Sources service");
}
