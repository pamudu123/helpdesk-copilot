import { NextResponse, type NextRequest } from "next/server";
import { TOKEN_COOKIE, verifyToken } from "@/lib/auth/jwt";

// Optimistic auth check: unauthenticated users are sent to /login. API routes answer 401
// themselves (they re-verify the token), so they are excluded here.
const DEV_SECRET = "dev-secret-change-me-at-least-32-characters-long";

export async function proxy(request: NextRequest) {
  const secret = process.env.JWT_SECRET || (process.env.VERCEL_ENV ? "" : DEV_SECRET);
  const claims = secret && await verifyToken(request.cookies.get(TOKEN_COOKIE)?.value, secret);
  if (claims) return NextResponse.next();
  const url = new URL("/login", request.url);
  const next = request.nextUrl.pathname + request.nextUrl.search;
  if (next && next !== "/") url.searchParams.set("next", next);
  const res = NextResponse.redirect(url);
  if (request.cookies.has(TOKEN_COOKIE)) res.cookies.delete(TOKEN_COOKIE);
  return res;
}

export const config = {
  matcher: ["/((?!login|api|_next/static|_next/image|favicon.ico|dev/preview).*)"],
};
