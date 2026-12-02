import Link from "next/link";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { Header } from "@/components/Header";
import { DashboardView, type DashboardData } from "@/components/analytics/DashboardView";
import { getSession } from "@/lib/auth/session";
import { sourcesFetch } from "@/lib/upstream";

export const dynamic = "force-dynamic";

const PERIODS = [30, 90, 180, 365];

// Team-lead dashboard. Data comes from the sources service with the user's token (no model
// involved); the sources service decides who is a team lead and what each count may include.
export default async function DashboardPage({ searchParams }: { searchParams: Promise<{ days?: string }> }) {
  const session = await getSession();
  if (!session) redirect("/login?next=/dashboard");
  const { days: raw } = await searchParams;
  const days = PERIODS.includes(Number(raw)) ? Number(raw) : 90;
  const res = await sourcesFetch(`/analytics/dashboard?days=${days}`, { bearer: `Bearer ${session.token}` });

  let body: ReactNode;
  if (res?.status === 403) {
    body = (
      <div className="mx-auto mt-16 max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center" data-testid="dashboard-not-allowed">
        <h1 className="text-base font-semibold text-slate-900">The dashboard is for team leads</h1>
        <p className="mt-2 text-sm text-slate-600">
          You are signed in as {session.user.name}. Team leads see SLA breaches, backlog age and recurring issues for their
          groups here. You can ask the same questions in the chat, and the answers cover the cases you can access.
        </p>
        <Link
          href={`/?ask=${encodeURIComponent("What breached SLA last quarter?")}`}
          className="mt-4 inline-block rounded bg-blue-600 px-3 py-1.5 text-sm text-white hover:bg-blue-700"
        >
          Ask in the chat
        </Link>
      </div>
    );
  } else if (!res || !res.ok) {
    body = (
      <p role="alert" className="mx-auto mt-16 max-w-md rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
        The dashboard data is not available right now{res ? ` (status ${res.status})` : ""}. Try again in a moment.
      </p>
    );
  } else {
    const data = (await res.json()) as DashboardData;
    body = <DashboardView data={data} days={days} periods={PERIODS} />;
  }

  return (
    <div className="flex min-h-dvh flex-col bg-slate-50">
      <Header user={session.user} />
      <main className="flex-1 overflow-auto">{body}</main>
    </div>
  );
}
