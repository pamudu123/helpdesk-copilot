import { getBearer } from "@/lib/auth/session";
import { parseFeedback } from "@/lib/feedback";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

// Thumbs up / down on an answer (CONTRACTS.md §9b). Stored by sources as the signed-in user
// (RLS: own rows only); one rating per answer, a second POST changes it.
export async function POST(req: Request) {
  const bearer = await getBearer();
  if (!bearer) return jsonError(401, "unauthenticated", "Sign in again.");
  const parsed = parseFeedback(await req.json().catch(() => null));
  if (!parsed.ok) return jsonError(400, "bad_request", parsed.error);
  const res = await sourcesFetch("/feedback", {
    method: "POST",
    bearer,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parsed.value),
  });
  return relay(res, "Sources service");
}
