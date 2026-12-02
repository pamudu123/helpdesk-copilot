import "server-only";
import { cookies } from "next/headers";
import { config } from "@/lib/config";
import { TOKEN_COOKIE, verifyToken } from "./jwt";
import { findUserById, type DemoUser } from "./users";

// The only place the web app reads the session. Swap this module for Supabase Auth later.

export type Session = { token: string; user: DemoUser | { id: string; email: string; name: string; title: string } };

export async function getSession(): Promise<Session | null> {
  const token = (await cookies()).get(TOKEN_COOKIE)?.value;
  const claims = await verifyToken(token, config.jwtSecret);
  if (!token || !claims) return null;
  const user =
    findUserById(claims.sub) ?? { id: claims.sub, email: claims.email, name: claims.email, title: "" };
  return { token, user };
}

/** Authorization header value for server-side calls to agent / sources, or null. */
export async function getBearer(): Promise<string | null> {
  const s = await getSession();
  return s ? `Bearer ${s.token}` : null;
}
