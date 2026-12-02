import { redirect } from "next/navigation";
import { Header } from "@/components/Header";
import { QueueView } from "@/components/queue/QueueView";
import { getSession } from "@/lib/auth/session";
import type { QueueResponse, WatchesResponse } from "@/lib/queue";
import { sourcesFetch } from "@/lib/upstream";

// My queue (CONTRACTS §8b): data comes from the sources REST endpoints as the signed-in user (RLS),
// not from the model. Watched issues are compared with live Jira on every page load.
export const dynamic = "force-dynamic";

async function load<T>(path: string, bearer: string, what: string): Promise<{ data: T | null; error: string | null }> {
  const res = await sourcesFetch(path, { bearer });
  if (!res) return { data: null, error: `The ${what} service did not respond. Try again in a moment.` };
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    return { data: null, error: body?.error?.message ? `${what}: ${body.error.message}` : `${what} failed (${res.status}).` };
  }
  return { data: (await res.json()) as T, error: null };
}

export default async function QueuePage() {
  const session = await getSession();
  if (!session) redirect("/login?next=/queue");
  const bearer = `Bearer ${session.token}`;
  const [queue, watches] = await Promise.all([
    load<QueueResponse>("/queue", bearer, "ServiceNow"),
    load<WatchesResponse>("/watches", bearer, "Jira"),
  ]);
  return (
    <div className="flex min-h-dvh flex-col bg-slate-50">
      <Header user={session.user} />
      <main className="mx-auto w-full max-w-5xl p-6">
        <QueueView queue={queue.data} watches={watches.data} queueError={queue.error} watchError={watches.error} />
      </main>
    </div>
  );
}
