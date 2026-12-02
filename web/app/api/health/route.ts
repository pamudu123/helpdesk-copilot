import { NextResponse } from "next/server";
import { config } from "@/lib/config";

export const dynamic = "force-dynamic";

async function probe(url: string) {
  try {
    const res = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(4000) });
    const body = await res.json().catch(() => null);
    return { reachable: res.ok, status: res.status, body };
  } catch {
    return { reachable: false, status: 0, body: null };
  }
}

// Health of the sources and agent services (both endpoints are unauthenticated).
export async function GET() {
  const [sources, agent] = await Promise.all([
    probe(`${config.sourcesUrl}/health`),
    probe(`${config.agentUrl}/health`),
  ]);
  return NextResponse.json({ sources, agent });
}
