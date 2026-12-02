import "@/lib/telemetry-off";
import { HttpAgent } from "@ag-ui/client";
import { CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";
import { cookies } from "next/headers";
import { TOKEN_COOKIE, verifyToken } from "@/lib/auth/jwt";
import { config } from "@/lib/config";
import { AGENT_NAME } from "@/lib/types";

// CopilotKit runtime → Python Deep Agents agent over AG-UI.
// The user's JWT lives in the httpOnly `ci_token` cookie; it is attached here, server-side, as
// `Authorization: Bearer <jwt>` on every agent request. The browser never handles the token.

export const dynamic = "force-dynamic";
export const maxDuration = 300;

const runtime = new CopilotRuntime({
  // Per-request factory so each call carries the caller's own token.
  agents: async ({ request }) => {
    const token = request.headers.get("x-ci-internal-token") ?? "";
    return {
      [AGENT_NAME]: new HttpAgent({
        url: `${config.agentUrl}/agent`,
        headers: { Authorization: `Bearer ${token}` },
      }),
    };
  },
  // A2UI generative UI (CONTRACTS §11): adds the `render_ui` tool and the catalogue guide to
  // runs of case_intel and validates its operations before they reach the browser.
  generativeUI: { agents: [AGENT_NAME] },
  // Never forward browser-supplied credentials or our internal header to the agent.
  forwardHeaders: { deny: ["authorization", "cookie", "x-ci-internal-token"] },
  // Scope in-memory threads to the signed-in user.
  identifyUser: async (request) => {
    const claims = await verifyToken(request.headers.get("x-ci-internal-token"), config.jwtSecret);
    if (!claims) throw new Response("Unauthorized", { status: 401 });
    return { id: claims.sub, name: claims.email };
  },
});

const handler = createCopilotRuntimeHandler({ runtime, basePath: "/api/copilotkit" });

async function handle(req: Request): Promise<Response> {
  const token = (await cookies()).get(TOKEN_COOKIE)?.value;
  const claims = await verifyToken(token, config.jwtSecret);
  if (!token || !claims) {
    return Response.json({ error: { code: "unauthenticated", message: "Sign in again." } }, { status: 401 });
  }
  const headers = new Headers(req.headers);
  headers.delete("authorization");
  headers.set("x-ci-internal-token", token);
  const init: RequestInit & { duplex?: "half" } = {
    method: req.method,
    headers,
    body: req.method === "GET" || req.method === "HEAD" ? undefined : req.body,
    signal: req.signal,
    duplex: "half",
  };
  return handler(new Request(req.url, init));
}

export { handle as GET, handle as POST, handle as PATCH, handle as DELETE };
