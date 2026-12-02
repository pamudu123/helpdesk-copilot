import { getBearer } from "@/lib/auth/session";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

// Demo controls: change a Jira issue's fix version (or reset it) so "Changed since you watched" can be shown.
const KEY = /^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$/;
const VERSION = /^[\w.-]{1,40}$/;

export async function POST(req: Request, ctx: { params: Promise<{ key: string }> }) {
  if (!(await getBearer())) return jsonError(401, "unauthenticated", "Sign in again.");
  const { key } = await ctx.params;
  if (!KEY.test(key)) return jsonError(400, "bad_request", "Invalid issue key");
  const body = await req.json().catch(() => null);
  let clean: Record<string, unknown>;
  if (body?.reset === true) clean = { reset: true };
  else if (Array.isArray(body?.fix_versions) && body.fix_versions.every((v: unknown) => typeof v === "string" && VERSION.test(v))) {
    clean = { fix_versions: body.fix_versions };
  } else return jsonError(400, "bad_request", "Body must be {fix_versions: [...]} or {reset: true}");
  return relay(
    await sourcesFetch(`/admin/jira/${encodeURIComponent(key.toUpperCase())}`, {
      method: "POST",
      admin: true,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(clean),
    }),
    "Sources service",
  );
}
