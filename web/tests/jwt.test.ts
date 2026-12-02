// @vitest-environment node
import { decodeJwt, decodeProtectedHeader, SignJWT } from "jose";
import { describe, expect, it } from "vitest";
import { mintToken, verifyToken } from "@/lib/auth/jwt";
import { DEMO_USERS, findUserByKey } from "@/lib/auth/users";

const SECRET = "test-secret-at-least-32-characters-long!!";
const alice = findUserByKey("alice")!;

describe("dev JWT", () => {
  it("mints an HS256 token with Supabase-shaped claims", async () => {
    const token = await mintToken(alice, SECRET);
    expect(decodeProtectedHeader(token).alg).toBe("HS256");
    const claims = decodeJwt(token);
    expect(claims.sub).toBe("11111111-1111-4111-8111-111111111111");
    expect(claims.email).toBe("alice@aurelion.example");
    expect(claims.role).toBe("authenticated");
    expect(claims.aud).toBe("authenticated");
    expect(typeof claims.exp).toBe("number");
    expect(claims.exp! * 1000).toBeGreaterThan(Date.now());
  });

  it("verifies its own tokens", async () => {
    const token = await mintToken(alice, SECRET);
    const claims = await verifyToken(token, SECRET);
    expect(claims?.sub).toBe(alice.id);
  });

  it("rejects wrong secret, expired, wrong audience and garbage", async () => {
    const token = await mintToken(alice, SECRET);
    expect(await verifyToken(token, "another-secret-another-secret-123456")).toBeNull();
    expect(await verifyToken(await mintToken(alice, SECRET, -10), SECRET)).toBeNull();
    const wrongAud = await new SignJWT({ role: "authenticated" })
      .setProtectedHeader({ alg: "HS256" })
      .setSubject(alice.id)
      .setAudience("other")
      .setExpirationTime("1h")
      .sign(new TextEncoder().encode(SECRET));
    expect(await verifyToken(wrongAud, SECRET)).toBeNull();
    expect(await verifyToken("not-a-jwt", SECRET)).toBeNull();
    expect(await verifyToken(undefined, SECRET)).toBeNull();
  });

  it("has the three demo users with fixed UUIDs", () => {
    expect(DEMO_USERS.map((u) => u.id)).toEqual([
      "11111111-1111-4111-8111-111111111111",
      "22222222-2222-4222-8222-222222222222",
      "33333333-3333-4333-8333-333333333333",
    ]);
  });
});
