import { getBearer } from "@/lib/auth/session";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

const KEY = /^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$/;

export async function DELETE(_req: Request, ctx: { params: Promise<{ key: string }> }) {
  const bearer = await getBearer();
  if (!bearer) return jsonError(401, "unauthenticated", "Sign in again.");
  const { key } = await ctx.params;
  if (!KEY.test(key)) return jsonError(400, "bad_request", "Invalid issue key");
  return relay(await sourcesFetch(`/watches/${encodeURIComponent(key.toUpperCase())}`, { method: "DELETE", bearer }), "Sources service");
}
