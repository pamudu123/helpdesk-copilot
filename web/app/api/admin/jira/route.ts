import { getBearer } from "@/lib/auth/session";
import { jsonError, relay, sourcesFetch } from "@/lib/upstream";

// Demo controls: which Jira issues were changed by the demo (ADMIN_TOKEN stays on the server).
export async function GET() {
  if (!(await getBearer())) return jsonError(401, "unauthenticated", "Sign in again.");
  return relay(await sourcesFetch("/admin/jira", { admin: true }), "Sources service");
}
