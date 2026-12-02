import Link from "next/link";
import { signOut } from "@/lib/auth/actions";

export function Header({ user }: { user?: { name: string; email: string; title: string } | null }) {
  return (
    <header className="flex h-12 shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4">
      <Link href="/" className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <span className="inline-flex h-6 w-6 items-center justify-center rounded bg-blue-600 text-[11px] font-bold text-white">CI</span>
        Case Intelligence
      </Link>
      {user && (
        <div className="flex items-center gap-3 text-sm">
          <nav className="flex items-center gap-3" aria-label="Main">
            <Link href="/" className="text-slate-600 hover:text-blue-700">Chat</Link>
            <Link href="/queue" className="text-slate-600 hover:text-blue-700" data-testid="nav-queue">My queue</Link>
            {user.title === "Team Lead" && (
              <Link href="/dashboard" className="text-slate-600 hover:text-blue-700" data-testid="dashboard-link">Dashboard</Link>
            )}
          </nav>
          <span className="text-slate-700" data-testid="current-user">
            {user.email}
            {user.title && <span className="text-slate-400"> · {user.title}</span>}
          </span>
          <form action={signOut}>
            <button type="submit" className="btn-xs">
              Sign out
            </button>
          </form>
        </div>
      )}
    </header>
  );
}
