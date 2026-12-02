import "server-only";
import { NextResponse } from "next/server";
import { config } from "@/lib/config";

export function jsonError(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status });
}

/** Fetch from the sources service. Never throws; network failures become a 502-style result. */
export async function sourcesFetch(
  path: string,
  init: RequestInit & { bearer?: string | null; admin?: boolean } = {},
): Promise<Response | null> {
  const { bearer, admin, headers, ...rest } = init;
  const h = new Headers(headers);
  if (bearer) h.set("Authorization", bearer);
  if (admin) h.set("X-Admin-Token", config.adminToken);
  try {
    return await fetch(`${config.sourcesUrl}${path}`, {
      ...rest,
      headers: h,
      cache: "no-store",
      signal: rest.signal ?? AbortSignal.timeout(10_000),
    });
  } catch {
    return null;
  }
}

/** Relay an upstream JSON response (status + body) to the browser. */
export async function relay(res: Response | null, what: string) {
  if (!res) return jsonError(502, "source_unavailable", `${what} is not reachable`);
  const text = await res.text();
  let body: unknown;
  try {
    body = text ? JSON.parse(text) : {};
  } catch {
    body = { error: { code: "bad_gateway", message: `${what} returned a non-JSON response` } };
  }
  return NextResponse.json(body, { status: res.status });
}
