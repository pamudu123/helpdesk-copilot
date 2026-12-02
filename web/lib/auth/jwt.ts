import { SignJWT, jwtVerify } from "jose";

// Token shape matches a Supabase access token (CONTRACTS.md §4), so Supabase Auth can replace
// dev login without changing the agent or sources.
export const TOKEN_COOKIE = "ci_token";
export const TOKEN_TTL_SECONDS = 8 * 60 * 60;

export type TokenClaims = {
  sub: string;
  email: string;
  role: "authenticated";
  aud: "authenticated";
  exp: number;
  iat?: number;
};

function key(secret: string): Uint8Array {
  return new TextEncoder().encode(secret);
}

export async function mintToken(
  user: { id: string; email: string },
  secret: string,
  ttlSeconds = TOKEN_TTL_SECONDS,
): Promise<string> {
  return new SignJWT({ email: user.email, role: "authenticated" })
    .setProtectedHeader({ alg: "HS256", typ: "JWT" })
    .setSubject(user.id)
    .setAudience("authenticated")
    .setIssuedAt()
    .setExpirationTime(Math.floor(Date.now() / 1000) + ttlSeconds)
    .sign(key(secret));
}

/** Returns the claims, or null when the token is missing, expired or invalid. */
export async function verifyToken(
  token: string | undefined | null,
  secret: string,
): Promise<TokenClaims | null> {
  if (!token) return null;
  try {
    const { payload } = await jwtVerify(token, key(secret), {
      algorithms: ["HS256"],
      audience: "authenticated",
    });
    if (typeof payload.sub !== "string" || payload.role !== "authenticated") return null;
    return payload as unknown as TokenClaims;
  } catch {
    return null;
  }
}
